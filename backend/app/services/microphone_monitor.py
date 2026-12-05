
"""Optional sounddevice microphone chunk capture manager. No raw audio is persisted."""
import threading, time
import numpy as np

class MicrophoneSession:
    def __init__(self, device, zone, on_audio, chunk_seconds=3.0, sample_rate=16000):
        self.device=device; self.zone=zone; self.on_audio=on_audio
        self.chunk_seconds=max(1.0,float(chunk_seconds)); self.sample_rate=int(sample_rate)
        self.status="stopped"; self.error=None; self.chunks=0; self.last_chunk_ts=None
        self.stream=None; self.buffer=[]; self.lock=threading.RLock()
    def start(self):
        try:
            import sounddevice as sd
            block=int(self.sample_rate*self.chunk_seconds)
            def callback(indata, frames, time_info, status):
                if status: self.error=str(status)
                x=np.asarray(indata,dtype=np.float32).reshape(-1)
                with self.lock:
                    self.buffer.append(x.copy())
                    total=sum(len(a) for a in self.buffer)
                    if total >= block:
                        merged=np.concatenate(self.buffer); chunk=merged[:block]
                        remain=merged[block:]; self.buffer=[remain] if len(remain) else []
                    else: chunk=None
                if chunk is not None:
                    try:
                        self.on_audio(self.zone,chunk,self.sample_rate,time.time())
                        self.chunks+=1; self.last_chunk_ts=time.time()
                    except Exception as e: self.error=str(e)
            self.stream=sd.InputStream(device=self.device,samplerate=self.sample_rate,channels=1,dtype="float32",blocksize=block,callback=callback)
            self.stream.start(); self.status="online"; self.error=None
        except Exception as e:
            self.status="error"; self.error=str(e)
            raise
    def stop(self):
        if self.stream:
            try: self.stream.stop(); self.stream.close()
            except Exception: pass
        self.stream=None; self.status="stopped"
    def status_dict(self):
        return {"zone":self.zone,"status":self.status,"error":self.error,"chunks_processed":self.chunks,"last_chunk_ts":self.last_chunk_ts,"sample_rate":self.sample_rate}
class MicrophoneManager:
    def __init__(self): self.sessions={}
    def start(self,zone,device,on_audio,chunk_seconds=3):
        self.stop(zone)
        s=MicrophoneSession(device,zone,on_audio,chunk_seconds); s.start(); self.sessions[zone]=s; return s.status_dict()
    def stop(self,zone):
        s=self.sessions.pop(zone,None)
        if s: s.stop()
        return s.status_dict() if s else None
    def status(self): return {k:v.status_dict() for k,v in self.sessions.items()}
    def shutdown(self):
        for k in list(self.sessions): self.stop(k)
