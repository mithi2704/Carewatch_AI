import io, wave
from fastapi.testclient import TestClient
from app.main import app, settings
settings.api_keys.update({"a": "admin", "f": "family", "c": "caregiver"})
cl = TestClient(app); H = lambda k: {"Authorization": f"Bearer {k}"}

def test_health_open(): assert cl.get("/api/health").json()["status"] == "ok"
def test_auth_required(): assert cl.get("/api/incidents").status_code == 401
def test_caregiver_cannot_read_incidents(): assert cl.get("/api/incidents", headers=H("c")).status_code == 403
def test_family_cannot_post_events():
    assert cl.post("/api/events", headers=H("f"), json={"type": "visitor", "zone": "z"}).status_code == 403
def test_event_to_incident_and_ack():
    r = cl.post("/api/events", headers=H("a"), json={"type": "visitor", "zone": "z", "track_id": "T9"}); assert r.status_code == 200
    iid = r.json()["incidents"][0]
    assert cl.post(f"/api/incidents/{iid}/acknowledge", headers=H("f")).json()["status"] == "ack"
    assert cl.post(f"/api/incidents/{iid}/resolve?confirmed=true", headers=H("f")).json()["verified"] is True
def test_eval_not_invented(): assert cl.get("/api/ai/status", headers=H("a")).json()["evaluation"] == {"status": "Not evaluated"}
def test_silent_audio_rejected_by_quality_check():
    b = io.BytesIO(); w = wave.open(b, "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\x00\x00" * 16000); w.close()
    r = cl.post("/api/audio/analyze", headers=H("a"), data={"zone": "z"}, files={"file": ("a.wav", b.getvalue())})
    assert r.json()["audio_quality"] == "silent"
def test_bad_image_rejected():
    assert cl.post("/api/camera/frame", headers=H("a"), data={"zone": "z", "camera_id": "c"}, files={"file": ("x.jpg", b"nope")}).status_code == 422


def test_websocket_ticket_issued_for_family():
    r=cl.post("/api/ws-ticket",headers=H("f"))
    assert r.status_code==200 and r.json()["expires_in"]==60 and r.json()["ticket"]

def test_recent_events_endpoint_family_access():
    r=cl.get("/api/events/recent",headers=H("f"))
    assert r.status_code==200 and "events" in r.json()


def test_ai_evaluation_endpoint_does_not_invent_metrics():
    r=cl.get("/api/ai/evaluation",headers=H("a"))
    assert r.status_code==200
    assert r.json()["detection"]["status"]=="Not evaluated"
    assert r.json()["audio"]["status"]=="Not evaluated"


def test_ccie_coverage_endpoint_reports_sensor_freshness():
    r=cl.get("/api/ccie/coverage",headers=H("f"))
    assert r.status_code==200 and isinstance(r.json(),dict)
