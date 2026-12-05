import time
from fastapi.testclient import TestClient
from app.main import app, settings
from app.services.totp_service import code_at

settings.api_keys.update({"phase5-admin-test":"admin"})
client = TestClient(app)
ADMIN = {"Authorization":"Bearer phase5-admin-test"}

def test_totp_rfc6238_style_window_and_invalid_code():
    secret="JBSWY3DPEHPK3PXP"
    now=1_700_000_000
    assert code_at(secret, now).isdigit()
    from app.services.totp_service import verify_code
    assert verify_code(secret, code_at(secret, now), timestamp=now)
    assert not verify_code(secret, "abcdef", timestamp=now)

def test_account_mfa_enrollment_login_recovery_and_disable():
    email="phase5-mfa@example.invalid"
    created=client.post("/api/admin/users",headers=ADMIN,json={
        "email":email,"display_name":"MFA Test","role":"family","password":"MFA-Strong-Password-52!"
    })
    assert created.status_code==200,created.text
    login=client.post("/api/auth/login",json={"email":email,"password":"MFA-Strong-Password-52!"})
    assert login.status_code==200
    token=login.json()["access_token"]
    headers={"Authorization":"Bearer "+token}
    setup=client.post("/api/auth/mfa/setup",headers=headers)
    assert setup.status_code==200
    secret=setup.json()["secret"]
    assert setup.json()["otpauth_uri"].startswith("otpauth://totp/")
    assert client.post("/api/auth/mfa/confirm",headers=headers,json={"code":"000000"}).status_code==400
    confirm=client.post("/api/auth/mfa/confirm",headers=headers,json={"code":code_at(secret,time.time())})
    assert confirm.status_code==200,confirm.text
    recovery=confirm.json()["recovery_codes"]
    assert len(recovery)==8
    assert client.get("/api/auth/mfa/status",headers=headers).status_code==401
    no_code=client.post("/api/auth/login",json={"email":email,"password":"MFA-Strong-Password-52!"})
    assert no_code.status_code==401 and no_code.json()["detail"]["mfa_required"] is True
    good=client.post("/api/auth/login",json={"email":email,"password":"MFA-Strong-Password-52!","mfa_code":code_at(secret,time.time())})
    assert good.status_code==200,good.text
    good_headers={"Authorization":"Bearer "+good.json()["access_token"]}
    disabled=client.post("/api/auth/mfa/disable",headers=good_headers,json={"code":recovery[0]})
    assert disabled.status_code==200,disabled.text
    assert client.get("/api/auth/mfa/status",headers=good_headers).status_code==401

def test_mfa_secret_is_not_stored_as_plaintext():
    email="phase5-encrypted@example.invalid"
    created=client.post("/api/admin/users",headers=ADMIN,json={
        "email":email,"display_name":"Encrypted MFA","role":"family","password":"Encrypted-Password-73!"
    })
    assert created.status_code==200
    login=client.post("/api/auth/login",json={"email":email,"password":"Encrypted-Password-73!"})
    headers={"Authorization":"Bearer "+login.json()["access_token"]}
    setup=client.post("/api/auth/mfa/setup",headers=headers).json()
    from app.main import security_store
    with security_store.lock:
        row=security_store.db.execute("SELECT secret_cipher FROM user_mfa WHERE user_id=?",(created.json()["id"],)).fetchone()
    assert setup["secret"].encode() not in bytes(row["secret_cipher"])
