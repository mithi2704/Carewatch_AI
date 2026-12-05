from app.config import Settings
from app.services.ccie_engine import CCIE

def mk(**kw): return CCIE(Settings(gap_seconds=60, window_seconds=120, audio_conf=0.6, min_audio_seconds=0.9, **kw))
def pres(c, role, present, ts, zone="bed"): return c.ingest(dict(type="presence", zone=zone, ts=ts, role=role, verified=True, present=present, quality_ok=True))
def gap(c, absent_at=0, now=100):
    pres(c, "dependent", True, absent_at); pres(c, "caregiver", False, absent_at); return c.tick(now)

def test_normal_coverage():
    c = mk(); pres(c, "dependent", True, 0); pres(c, "caregiver", True, 1)
    assert c.coverage("bed") == "normal" and not c.incidents
def test_gap_only_after_threshold():
    c = mk(); pres(c, "dependent", True, 0); pres(c, "caregiver", False, 0)
    assert c.tick(30) == [] and len(c.tick(61)) == 1
def test_no_duplicate_gap():
    c = mk(); gap(c); c.tick(200); c.tick(300); assert len(c.incidents) == 1
def test_unknown_role_never_changes_coverage():
    c = mk(); c.ingest(dict(type="presence", zone="bed", ts=0, role="unknown", verified=False, present=False))
    pres(c, "dependent", True, 0); assert c.tick(500) == []
def test_distress_in_gap_raises_to_high():
    c = mk(); gap(c); pres(c, "dependent", True, 99)
    c.ingest(dict(type="audio", zone="bed", ts=100, category="crying-like", confidence=0.8, duration=1.5))
    i = list(c.incidents.values())[0]; assert i["priority"] == "high" and "R3" in i["rules"] and len(i["evidence"]) == 2
def test_distress_below_threshold_ignored():
    c = mk(); c.ingest(dict(type="audio", zone="bed", ts=1, category="crying-like", confidence=0.3, duration=2)); assert not c.incidents
def test_isolated_sound_is_low_review():
    c = mk(); pres(c, "caregiver", True, 0)
    c.ingest(dict(type="audio", zone="bed", ts=5, category="shouting-like", confidence=0.9, duration=2))
    i = list(c.incidents.values())[0]; assert i["priority"] == "low" and i["rules"] == ["R4"]
def test_camera_loss_is_unknown_not_absent():
    c = mk(); gap(c); c.ingest(dict(type="device", zone="bed", ts=101, device="camera", available=False))
    assert c.coverage("bed") == "monitoring_unavailable" and c.zones["bed"].absent_since is None and c.tick(1000) == []
def test_mic_off_ignores_audio():
    c = mk(); c.ingest(dict(type="device", zone="bed", ts=0, device="microphone", available=False))
    c.ingest(dict(type="audio", zone="bed", ts=1, category="crying-like", confidence=0.95, duration=3)); assert not c.incidents
def test_coverage_restored_keeps_history():
    c = mk(); gap(c); pres(c, "caregiver", True, 150)
    g = list(c.incidents.values())[0]; assert "R7" in g["rules"] and len(g["history"]) >= 2 and c.zones["bed"].gap_id is None
def test_visitor_expected_vs_unregistered():
    c = mk(); c.expected.append(dict(name="Nurse", start_ts=0, end_ts=100))
    c.ingest(dict(type="visitor", zone="bed", ts=50, track_id="T1")); assert not c.incidents
    c.ingest(dict(type="visitor", zone="bed", ts=500, track_id="T2")); assert len(c.incidents) == 1
def test_visitor_sensitivity():
    c = mk(visitor_sensitivity="low"); c.ingest(dict(type="visitor", zone="z", ts=1, track_id="T")); assert not c.incidents
    c = mk(visitor_sensitivity="high"); c.ingest(dict(type="visitor", zone="z", ts=1, track_id="T")); assert list(c.incidents.values())[0]["priority"] == "medium"
def test_inactivity_states_not_equivalent():
    c = mk(); c.ingest(dict(type="activity", zone="bed", ts=1, state="camera_obstructed")); assert not c.incidents
    c.ingest(dict(type="activity", zone="bed", ts=2, state="no_movement")); assert len(c.incidents) == 1
