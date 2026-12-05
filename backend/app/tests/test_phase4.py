from fastapi.testclient import TestClient
from app.main import app, settings

settings.api_keys.update({"phase4-admin-test":"admin","phase4-family-test":"family"})
client = TestClient(app)
ADMIN={"Authorization":"Bearer phase4-admin-test"}

def test_account_provision_login_me_and_logout():
    email="phase4-test@example.invalid"
    created=client.post("/api/admin/users",headers=ADMIN,json={
        "email":email,"display_name":"Phase Four Test","role":"family","password":"Long-Enough-Password-42!"
    })
    assert created.status_code == 200, created.text
    login=client.post("/api/auth/login",json={"email":email,"password":"Long-Enough-Password-42!"})
    assert login.status_code == 200, login.text
    token=login.json()["access_token"]
    headers={"Authorization":"Bearer "+token}
    me=client.get("/api/auth/me",headers=headers)
    assert me.status_code==200 and me.json()["user"]["role"]=="family"
    assert client.get("/api/incidents",headers=headers).status_code==200
    assert client.post("/api/auth/logout",headers=headers).json()["logged_out"] is True
    assert client.get("/api/incidents",headers=headers).status_code==401

def test_account_password_policy_and_role_restrictions():
    bad=client.post("/api/admin/users",headers=ADMIN,json={
        "email":"weak@example.invalid","display_name":"Weak","role":"family","password":"short"
    })
    assert bad.status_code==422
    assert client.get("/api/admin/users",headers={"Authorization":"Bearer phase4-family-test"}).status_code==403

def test_consent_and_security_audit_are_recorded():
    consent=client.post("/api/privacy/consent",headers=ADMIN,json={
        "subject":"household-01","purpose":"camera monitoring","granted":True,"note":"consent recorded offline"
    })
    assert consent.status_code==200
    assert any(x["purpose"]=="camera monitoring" for x in client.get("/api/privacy/consent",headers=ADMIN).json()["records"])
    assert client.get("/api/admin/security/audit",headers=ADMIN).status_code==200

def test_security_headers_present():
    r=client.get("/api/health")
    assert r.headers.get("x-content-type-options")=="nosniff"
    assert r.headers.get("x-frame-options")=="DENY"


def test_disabling_user_revokes_existing_session():
    email="phase4-disable@example.invalid"
    created=client.post("/api/admin/users",headers=ADMIN,json={
        "email":email,"display_name":"Disable Test","role":"caregiver","password":"Another-Strong-Password-93!"
    })
    assert created.status_code==200
    login=client.post("/api/auth/login",json={"email":email,"password":"Another-Strong-Password-93!"})
    token=login.json()["access_token"]
    user_id=created.json()["id"]
    disabled=client.post(f"/api/admin/users/{user_id}/disable",headers=ADMIN)
    assert disabled.status_code==200
    assert client.get("/api/auth/me",headers={"Authorization":"Bearer "+token}).status_code==401

def test_consent_requires_boolean_granted():
    r=client.post("/api/privacy/consent",headers=ADMIN,json={
        "subject":"household","purpose":"microphone","granted":"false"
    })
    assert r.status_code==422


def test_last_enabled_administrator_cannot_be_disabled():
    created=client.post("/api/admin/users",headers=ADMIN,json={
        "email":"phase4-last-admin@example.invalid","display_name":"Last Admin","role":"admin",
        "password":"Admin-Strong-Password-94!"
    })
    assert created.status_code==200
    user_id=created.json()["id"]
    response=client.post(f"/api/admin/users/{user_id}/disable",headers=ADMIN)
    assert response.status_code==409
