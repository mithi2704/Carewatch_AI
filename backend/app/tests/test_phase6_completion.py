import os, tempfile
from fastapi.testclient import TestClient
from app.main import app, settings
from app.services.security_service import SecurityStore
from app.services.tenant_guard import enforce_household_database

settings.api_keys.update({"phase6-admin-test":"admin"})
client=TestClient(app)
ADMIN={"Authorization":"Bearer phase6-admin-test"}


def test_email_verification_and_password_reset_tokens_are_single_use():
    email="phase6-flow@example.invalid"
    created=client.post("/api/admin/users",headers=ADMIN,json={
        "email":email,"display_name":"Phase Six","role":"family","password":"Strong-Phase6-Password!"
    })
    assert created.status_code==200,created.text
    verify_token=created.json().get("development_verification_token")
    assert verify_token
    verified=client.post("/api/auth/verify-email",json={"token":verify_token})
    assert verified.status_code==200 and verified.json()["verified"] is True
    assert client.post("/api/auth/verify-email",json={"token":verify_token}).status_code==400
    reset_request=client.post("/api/auth/request-password-reset",json={"email":email})
    assert reset_request.status_code==200
    reset_token=reset_request.json().get("development_token")
    assert reset_token
    reset=client.post("/api/auth/reset-password",json={"token":reset_token,"new_password":"Another-Strong-Phase6-Password!"})
    assert reset.status_code==200 and reset.json()["sessions_revoked"] is True
    assert client.post("/api/auth/reset-password",json={"token":reset_token,"new_password":"Yet-Another-Strong-Password!"}).status_code==400
    login=client.post("/api/auth/login",json={"email":email,"password":"Another-Strong-Phase6-Password!"})
    assert login.status_code==200


def test_unknown_email_reset_response_does_not_reveal_account_existence():
    r=client.post("/api/auth/request-password-reset",json={"email":"not-a-real-account@example.invalid"})
    assert r.status_code==200 and "development_token" not in r.json()


def test_household_database_marker_rejects_cross_household_reuse():
    with tempfile.TemporaryDirectory() as td:
        path=os.path.join(td,"tenant.db")
        old=os.environ.get("HOUSEHOLD_ID")
        try:
            os.environ["HOUSEHOLD_ID"]="household-alpha"
            assert enforce_household_database(path,"production")=="household-alpha"
            os.environ["HOUSEHOLD_ID"]="household-beta"
            try:
                enforce_household_database(path,"production")
                assert False,"expected cross-household DB reuse to fail"
            except RuntimeError as exc:
                assert "different HOUSEHOLD_ID" in str(exc)
        finally:
            if old is None: os.environ.pop("HOUSEHOLD_ID",None)
            else: os.environ["HOUSEHOLD_ID"]=old


def test_tenant_info_reports_single_household_deployment_boundary():
    r=client.get("/api/tenant/info",headers=ADMIN)
    assert r.status_code==200
    assert r.json()["isolation_mode"]=="one-household-per-deployment"
    assert r.json()["shared_multi_tenant_database"] is False


def test_ccie_end_to_end_gap_escalation_and_camera_loss_scenario():
    from app.config import Settings
    from app.services.ccie_engine import CCIE
    engine=CCIE(Settings(gap_seconds=30,window_seconds=60,audio_conf=.6,min_audio_seconds=.8,observation_timeout_seconds=120))
    def presence(role,present,ts):
        return engine.ingest({"type":"presence","zone":"test-room","ts":ts,"role":role,"verified":True,"quality_ok":True,"present":present})
    presence("dependent",True,1000)
    presence("caregiver",True,1000)
    presence("caregiver",False,1010)
    assert not engine.tick(1039)
    opened=engine.tick(1041)
    assert len(opened)==1
    engine.ingest({"type":"audio","zone":"test-room","ts":1042,"category":"crying-like","confidence":.9,"duration":1.2})
    incident=engine.incidents[opened[0]]
    assert incident["priority"]=="high"
    engine.ingest({"type":"device","zone":"test-room","ts":1043,"device":"camera","available":False})
    assert engine.coverage("test-room")=="monitoring_unavailable"
    assert engine.tick(5000)==[]


def test_verified_email_enforcement_can_be_enabled(monkeypatch):
    email="phase6-unverified@example.invalid"
    created=client.post("/api/admin/users",headers=ADMIN,json={
        "email":email,"display_name":"Unverified","role":"family","password":"Strong-Phase6-Password!"
    })
    assert created.status_code==200
    monkeypatch.setenv("REQUIRE_VERIFIED_EMAIL","true")
    blocked=client.post("/api/auth/login",json={"email":email,"password":"Strong-Phase6-Password!"})
    assert blocked.status_code==403
    token=created.json()["development_verification_token"]
    assert client.post("/api/auth/verify-email",json={"token":token}).status_code==200
    allowed=client.post("/api/auth/login",json={"email":email,"password":"Strong-Phase6-Password!"})
    assert allowed.status_code==200
    monkeypatch.delenv("REQUIRE_VERIFIED_EMAIL",raising=False)


def test_email_notification_is_not_marked_accepted_when_smtp_is_unconfigured(monkeypatch):
    import app.main as main
    records = {}
    monkeypatch.setenv("NOTIFICATION_EMAIL_TO", "family@example.invalid")
    monkeypatch.setattr(main, "send_email", lambda *args, **kwargs: False)
    monkeypatch.setattr(main.repo, "put", lambda kind, key, value: records.update({(kind, key): value}))
    main.send_notification({"id": "phase6-email-not-configured", "priority": "high", "zone": "test-room"})
    saved = records[("notification_delivery", "phase6-email-not-configured")]
    assert saved["status"] == "failed"
    assert saved["failed_channels"] == ["email"]


def test_email_notification_records_provider_acceptance_not_human_delivery(monkeypatch):
    import app.main as main
    records = {}
    monkeypatch.setenv("NOTIFICATION_EMAIL_TO", "family@example.invalid")
    monkeypatch.setattr(main, "send_email", lambda *args, **kwargs: True)
    monkeypatch.setattr(main.repo, "put", lambda kind, key, value: records.update({(kind, key): value}))
    main.send_notification({"id": "phase6-email-accepted", "priority": "high", "zone": "test-room"})
    saved = records[("notification_delivery", "phase6-email-accepted")]
    assert saved["status"] == "accepted_by_provider"
    assert saved["channels"] == ["email_accepted_by_smtp"]


def test_family_and_caregiver_accounts_enforce_role_permissions():
    family = client.post("/api/admin/users", headers=ADMIN, json={
        "email":"phase6-family-e2e@example.invalid", "display_name":"Family Pilot", "role":"family",
        "password":"Strong-Family-Phase6-Password!"
    })
    caregiver = client.post("/api/admin/users", headers=ADMIN, json={
        "email":"phase6-caregiver-e2e@example.invalid", "display_name":"Caregiver Pilot", "role":"caregiver",
        "password":"Strong-Caregiver-Phase6-Password!"
    })
    assert family.status_code == 200 and caregiver.status_code == 200
    family_login = client.post("/api/auth/login", json={"email":"phase6-family-e2e@example.invalid", "password":"Strong-Family-Phase6-Password!"})
    caregiver_login = client.post("/api/auth/login", json={"email":"phase6-caregiver-e2e@example.invalid", "password":"Strong-Caregiver-Phase6-Password!"})
    assert family_login.status_code == 200 and caregiver_login.status_code == 200
    family_headers = {"Authorization":"Bearer "+family_login.json()["access_token"]}
    caregiver_headers = {"Authorization":"Bearer "+caregiver_login.json()["access_token"]}
    assert client.get("/api/incidents", headers=family_headers).status_code == 200
    assert client.get("/api/admin/users", headers=family_headers).status_code == 403
    assert client.get("/api/ai/status", headers=caregiver_headers).status_code == 200
    assert client.get("/api/incidents", headers=caregiver_headers).status_code == 403
