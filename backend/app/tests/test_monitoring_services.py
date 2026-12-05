
import time
import numpy as np
import pytest

def test_camera_session_reconnect_and_frame_callback(monkeypatch):
    from app.services.camera_monitor import CameraSession
    class FakeCapture:
        def __init__(self, src): self.n=0; self.open=True
        def set(self,*a): pass
        def isOpened(self): return self.open
        def read(self):
            self.n+=1
            if self.n>4: time.sleep(.02)
            return True, np.zeros((24,24,3),dtype=np.uint8)
        def release(self): self.open=False
    monkeypatch.setattr("app.services.camera_monitor.cv2.VideoCapture",FakeCapture)
    seen=[]
    s=CameraSession("cam-test",0,"z1",lambda *a:seen.append(a),sample_interval=.05)
    s.start(); time.sleep(.18); s.pause()
    assert s.status_dict()["status"]=="paused"
    assert seen
    s.resume(); time.sleep(.08); s.stop()
    assert s.status_dict()["status"]=="stopped"

def test_camera_manager_control_unknown_session():
    from app.services.camera_monitor import CameraManager
    m=CameraManager()
    assert m.control("missing","stop") is None
    assert m.status()=={}

def test_person_detector_reports_not_loaded():
    from app.services.person_detection import PersonDetector
    d=PersonDetector("missing-weights.pt")
    s=d.status()
    assert s["status"]=="not loaded"
    assert s["tracker"]=="ByteTrack"

def test_activity_tracker_distinguishes_initial_insufficient_data():
    from app.services.activity_service import ActivityTracker
    a=ActivityTracker(10)
    frame=np.full((80,80,3),120,dtype=np.uint8)
    result=a.update("cam",frame,1,time.time())
    assert result["state"]=="insufficient_data"

def test_audio_quality_rejects_silence():
    from app.services.preprocessing import audio_quality
    assert audio_quality(np.zeros(16000,dtype=np.float32))=="silent"


def test_activity_tracker_reports_obstruction_and_uses_hysteresis():
    from app.services.activity_service import ActivityTracker
    tracker=ActivityTracker(10,motion_threshold=0.5,movement_confirm_frames=2)
    dark=np.zeros((100,100,3),dtype=np.uint8)
    assert tracker.update("dark",dark,1,0)["state"]=="camera_obstructed"
    base=np.full((100,100,3),100,dtype=np.uint8)
    # Add texture so the test frame represents a usable camera image.
    cv2 = __import__("cv2")
    for i in range(0,100,10): cv2.line(base,(i,0),(i,99),(120,120,120),1)
    for n in range(5): tracker.update("cam",base,1,n)
    moved=base.copy(); cv2.rectangle(moved,(25,20),(65,80),(240,240,240),-1)
    first=tracker.update("cam",moved,[{"bbox":[20,15,70,85]}],6)
    assert first["state"] in ("still_below_threshold","movement")
    second=tracker.update("cam",moved,[{"bbox":[20,15,70,85]}],7)
    assert second["state"]=="movement"
    assert second["motion_region"]=="person_roi"


def test_activity_tracker_no_movement_requires_elapsed_time():
    from app.services.activity_service import ActivityTracker
    import cv2
    tracker=ActivityTracker(5)
    frame=np.full((80,80,3),100,dtype=np.uint8)
    for i in range(5): tracker.update("cam",frame,1,i)
    assert tracker.update("cam",frame,1,6)["state"]=="still_below_threshold"
    assert tracker.update("cam",frame,1,12)["state"]=="no_movement"
