import time, uuid, os

class ModelUnavailable(Exception): pass

class PersonDetector:
    """YOLO person detection with per-camera ByteTrack persistence. No face recognition."""
    def __init__(s, weights, device=None):
        s.weights, s.model, s.err = weights, None, None
        s.device=device; s.last_latency_ms=None; s.last_inference_ts=None
        s.seen={}; s.missed={}; s.tracking_events=[]
    def load(s):
        if s.model: return
        try:
            if not os.getenv("YOLO_CONFIG_DIR"):
                _root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".config"))
                os.environ["YOLO_CONFIG_DIR"] = _root
            from ultralytics import YOLO
            s.model = YOLO(s.weights)
        except Exception as e:
            s.err = str(e); raise ModelUnavailable(s.err)
    def detect(s, frame, camera_id, zone, min_conf):
        s.load(); t0 = time.perf_counter()
        kwargs={"persist":True,"tracker":"bytetrack.yaml","classes":[0],"conf":min_conf,"verbose":False}
        if s.device: kwargs["device"]=s.device
        try: r=s.model.track(frame,**kwargs)[0]
        except Exception as e:
            s.err=str(e); raise ModelUnavailable(f"Inference failed: {e}")
        ms=(time.perf_counter()-t0)*1000; s.last_latency_ms=round(ms,1); s.last_inference_ts=time.time()
        out=[]; active=set(); events=[]
        for b in r.boxes:
            tid=int(b.id[0]) if b.id is not None else None
            track_id=f"{camera_id}:T{tid}" if tid is not None else None
            if track_id:
                active.add(track_id)
                if track_id not in s.seen:
                    events.append({"type":"person_entered_view","track_id":track_id,"camera_id":camera_id,"zone":zone,"ts":s.last_inference_ts})
                s.seen[track_id]=s.last_inference_ts; s.missed[track_id]=0
            out.append(dict(event_id=str(uuid.uuid4()),ts=s.last_inference_ts,camera_id=camera_id,zone=zone,
                track_id=track_id,bbox=[float(v) for v in b.xyxy[0]],cls="person",
                confidence=float(b.conf[0]),tracking_status="tracked" if track_id else "untracked",
                latency_ms=round(ms,1),model_version=s.weights))
        for tid in list(s.seen):
            if tid not in active:
                s.missed[tid]=s.missed.get(tid,0)+1
                if s.missed[tid]>=5:
                    events.append({"type":"person_left_view","track_id":tid,"camera_id":camera_id,"zone":zone,"ts":s.last_inference_ts})
                    del s.seen[tid]; del s.missed[tid]
        s.tracking_events=events
        return out
    def status(s):
        try:
            import torch
            device=s.device or ("cuda" if torch.cuda.is_available() else "cpu")
        except Exception: device=s.device or "auto"
        return dict(name="Person detector (YOLO + ByteTrack)",version=s.weights,
                    status="loaded" if s.model else ("error: "+s.err if s.err else "not loaded"),
                    device=device,last_inference_ts=s.last_inference_ts,latency_ms=s.last_latency_ms,
                    tracker="ByteTrack",tracking_active=bool(s.model))
