from app.services.ccie_engine import CCIE

def test_ccie_state_round_trip():
    source=CCIE(type("Cfg",(),{"audio_conf":0.6,"min_audio_seconds":0.9,"visitor_sensitivity":"normal","gap_seconds":5,"window_seconds":30,"inactivity_seconds":60})())
    source.ingest({"type":"visitor","zone":"kitchen","track_id":"T7","ts":100})
    source.expected.append({"name":"expected","start_ts":90,"end_ts":110,"used":False})
    state=source.export_state()
    restored=CCIE(source.cfg)
    restored.restore_state(state)
    assert restored.incidents.keys()==source.incidents.keys()
    assert "kitchen" in restored.zones
    assert restored.expected[0]["name"]=="expected"

def test_restore_ignores_unknown_zone_fields():
    cfg=type("Cfg",(),{"audio_conf":0.6,"min_audio_seconds":0.9,"visitor_sensitivity":"normal","gap_seconds":5,"window_seconds":30,"inactivity_seconds":60})()
    engine=CCIE(cfg)
    engine.restore_state({"zones":{"room":{"cam":False,"future_field":"ignored"}}})
    assert engine.zones["room"].cam is False
    assert not hasattr(engine.zones["room"],"future_field")


def test_inactivity_incident_deduplicated_until_movement():
    cfg=type("Cfg",(),{"audio_conf":0.6,"min_audio_seconds":0.9,"visitor_sensitivity":"normal","gap_seconds":5,"window_seconds":30,"inactivity_seconds":60})()
    engine=CCIE(cfg)
    first=engine.ingest({"type":"activity","zone":"living","state":"no_movement","ts":100})
    second=engine.ingest({"type":"activity","zone":"living","state":"no_movement","ts":101})
    assert len(first)==1 and second==[]
    engine.ingest({"type":"activity","zone":"living","state":"movement","ts":102})
    third=engine.ingest({"type":"activity","zone":"living","state":"no_movement","ts":200})
    assert len(third)==1


def test_stale_observations_pause_care_gap_until_fresh_frame():
    cfg=type("Cfg",(),{"audio_conf":0.6,"min_audio_seconds":0.9,"visitor_sensitivity":"normal","gap_seconds":60,"window_seconds":30,"inactivity_seconds":60,"observation_timeout_seconds":20})()
    engine=CCIE(cfg)
    engine.ingest({"type":"presence","zone":"room","role":"dependent","verified":True,"present":True,"ts":100})
    engine.ingest({"type":"presence","zone":"room","role":"caregiver","verified":True,"present":False,"ts":100})
    assert engine.tick(161)==[]  # sensor stopped: unknown, not a care-gap inference
    resumed=engine.ingest({"type":"presence","zone":"room","role":"caregiver","verified":True,"present":False,"ts":161})
    assert resumed==[]  # the stale interval is excluded from the care-gap duration
    engine.ingest({"type":"presence","zone":"room","role":"caregiver","verified":True,"present":False,"ts":201})
    assert engine.tick(201)==[]
    resumed=engine.ingest({"type":"presence","zone":"room","role":"caregiver","verified":True,"present":False,"ts":221})
    assert len(resumed)==1  # only 60 seconds of fresh, observed absence accumulate


def test_camera_outage_does_not_leave_stale_gap_pointer_after_caregiver_returns():
    cfg=type("Cfg",(),{"audio_conf":0.6,"min_audio_seconds":0.9,"visitor_sensitivity":"normal","gap_seconds":5,"window_seconds":30,"inactivity_seconds":60,"observation_timeout_seconds":20})()
    engine=CCIE(cfg)
    engine.ingest({"type":"presence","zone":"room","role":"dependent","verified":True,"present":True,"ts":100})
    engine.ingest({"type":"presence","zone":"room","role":"caregiver","verified":True,"present":False,"ts":100})
    created=engine.tick(105); assert len(created)==1
    engine.ingest({"type":"device","zone":"room","device":"camera","available":False,"ts":106})
    engine.ingest({"type":"device","zone":"room","device":"camera","available":True,"ts":110})
    restored=engine.ingest({"type":"presence","zone":"room","role":"caregiver","verified":True,"present":True,"ts":111})
    assert created[0] in restored
    assert engine.zones["room"].gap_id is None
    assert engine.incidents[created[0]]["status"]=="open"  # history remains for human review
