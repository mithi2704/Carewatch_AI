#!/usr/bin/env python3
"""Local hardware smoke/soak test. Captures frames/audio briefly and discards raw media."""
import argparse, json, os, time
parser=argparse.ArgumentParser()
parser.add_argument('--seconds',type=int,default=15,help='Camera sampling duration per source')
parser.add_argument('--audio-seconds',type=int,default=2,help='Audio test duration; raw samples are discarded')
args=parser.parse_args()
results={"cameras":[],"audio":[],"notes":[],"duration_seconds":args.seconds}
sources=[(f'webcam:{i}',i) for i in range(6)]
rtsp=os.getenv('CAREWATCH_RTSP_URL','').strip()
if rtsp: sources.append(('configured_rtsp',rtsp))
try:
    import cv2
    for label,source in sources:
        cap=cv2.VideoCapture(source); opened=cap.isOpened(); frames=0; first_shape=None; started=time.time()
        while opened and time.time()-started<max(1,args.seconds):
            ok,frame=cap.read()
            if ok:
                frames+=1
                if first_shape is None: first_shape=list(frame.shape)
            else: time.sleep(.05)
        cap.release(); elapsed=max(.001,time.time()-started)
        results['cameras'].append({"source":label,"opened":bool(opened),"frames_read":frames,"elapsed_seconds":round(elapsed,2),"observed_fps":round(frames/elapsed,2),"frame_shape":first_shape})
except Exception as exc: results['notes'].append('OpenCV camera probe unavailable: '+type(exc).__name__)
try:
    import sounddevice as sd
    for i,dev in enumerate(sd.query_devices()):
        if int(dev.get('max_input_channels',0))>0:
            item={"index":i,"name":dev.get('name'),"input_channels":int(dev.get('max_input_channels'))}
            try:
                import numpy as np
                sr=int(min(max(int(dev.get('default_samplerate') or 16000),16000),48000))
                samples=sd.rec(max(1,int(args.audio_seconds*sr)),samplerate=sr,channels=1,dtype='float32',device=i)
                sd.wait()
                item.update(capture_ok=True,sample_rate=sr,rms=float(np.sqrt(np.mean(np.square(samples)))) if samples.size else 0.0)
                del samples
            except Exception as exc: item.update(capture_ok=False,error=type(exc).__name__)
            results['audio'].append(item)
except Exception as exc: results['notes'].append('Audio device probe unavailable: '+type(exc).__name__)
print(json.dumps(results,indent=2))
if not any(x.get('frames_read',0)>0 for x in results['cameras']): results['notes'].append('No camera returned frames; check device permissions, occupancy, RTSP reachability and firewall.')
if not any(x.get('capture_ok') for x in results['audio']): results['notes'].append('No audio capture succeeded; install sounddevice and check OS microphone permissions.')
print('\nIMPORTANT: Raw test frames and audio samples were discarded; this test does not validate AI accuracy.')
