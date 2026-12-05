
"""Continuous camera capture manager. Frames are processed by a caller callback.
RTSP URLs are accepted; credentials should be supplied through environment/config, not UI logs.
"""
import threading, time
import cv2

class CameraSession:
    def __init__(self, camera_id, source, zone, on_frame, sample_interval=0.5, reconnect_seconds=3.0):
        self.camera_id=str(camera_id); self.source=source; self.zone=zone; self.on_frame=on_frame
        self.sample_interval=max(0.05,float(sample_interval)); self.reconnect_seconds=max(1.0,float(reconnect_seconds))
        self.stop_event=threading.Event(); self.pause_event=threading.Event()
        self.thread=None; self.capture=None; self.status="stopped"; self.error=None
        self.last_frame_ts=None; self.frames=0; self.started_ts=None; self.lock=threading.RLock()
    def start(self):
        with self.lock:
            if self.thread and self.thread.is_alive(): return
            self.stop_event.clear(); self.pause_event.clear(); self.status="connecting"; self.error=None
            self.started_ts=time.time()
            self.thread=threading.Thread(target=self._run,name=f"camera-{self.camera_id}",daemon=True); self.thread.start()
    def pause(self):
        self.pause_event.set()
        with self.lock: self.status="paused"
    def resume(self):
        self.pause_event.clear()
        with self.lock:
            if self.thread and self.thread.is_alive(): self.status="connecting"
    def stop(self):
        self.stop_event.set()
        if self.capture:
            try: self.capture.release()
            except Exception: pass
        if self.thread and self.thread.is_alive(): self.thread.join(timeout=3)
        with self.lock: self.status="stopped"
    def _open(self):
        source=self.source
        if isinstance(source,str) and source.isdigit(): source=int(source)
        cap=cv2.VideoCapture(source)
        try: cap.set(cv2.CAP_PROP_BUFFERSIZE,1)
        except Exception: pass
        return cap
    def _run(self):
        while not self.stop_event.is_set():
            if self.pause_event.is_set():
                time.sleep(.1); continue
            try:
                self.capture=self._open()
                if not self.capture.isOpened():
                    self.status="offline"; self.error="Camera could not be opened"
                    self.capture.release(); self.capture=None
                    self.stop_event.wait(self.reconnect_seconds); continue
                self.status="online"; self.error=None
                last=0.0
                while not self.stop_event.is_set() and not self.pause_event.is_set():
                    ok,frame=self.capture.read()
                    if not ok or frame is None:
                        self.status="offline"; self.error="Frame read failed"; break
                    now=time.time()
                    if now-last >= self.sample_interval:
                        try:
                            self.on_frame(self.camera_id,self.zone,frame,now)
                            self.frames+=1; self.last_frame_ts=now; last=now
                            if self.status=="degraded": self.status="online"
                        except Exception as e:
                            self.status="degraded"
                            self.error=f"Frame processing error: {type(e).__name__}"
                    time.sleep(.005)
            except Exception as e:
                self.status="error"; self.error=str(e)
            finally:
                if self.capture:
                    try: self.capture.release()
                    except Exception: pass
                    self.capture=None
            if not self.stop_event.is_set() and not self.pause_event.is_set():
                self.stop_event.wait(self.reconnect_seconds)
        self.status="stopped"
    def status_dict(self):
        return {"camera_id":self.camera_id,"zone":self.zone,"status":self.status,"error":self.error,
                "last_frame_ts":self.last_frame_ts,"frames_processed":self.frames,"source_type":"rtsp" if isinstance(self.source,str) and self.source.lower().startswith("rtsp") else "webcam_or_url"}

class CameraManager:
    def __init__(self): self.sessions={}; self.lock=threading.RLock()
    def start(self,camera_id,source,zone,on_frame,sample_interval=.5):
        with self.lock:
            old=self.sessions.get(str(camera_id))
            if old: old.stop()
            s=CameraSession(camera_id,source,zone,on_frame,sample_interval); self.sessions[str(camera_id)]=s; s.start(); return s.status_dict()
    def control(self,camera_id,action):
        s=self.sessions.get(str(camera_id))
        if not s: return None
        if action=="pause": s.pause()
        elif action=="resume": s.resume()
        elif action=="stop": s.stop()
        return s.status_dict()
    def status(self): return {k:v.status_dict() for k,v in self.sessions.items()}
    def shutdown(self):
        for s in list(self.sessions.values()): s.stop()
