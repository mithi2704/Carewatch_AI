import io, wave, math
import numpy as np, cv2
from scipy.signal import resample_poly

def frame_quality(bgr):
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    if g.mean() < 15: return False, "too dark or lens obstructed"
    if cv2.Laplacian(g, cv2.CV_64F).var() < 20: return False, "blurred or obstructed"
    return True, "ok"

def decode_wav(raw):
    with wave.open(io.BytesIO(raw)) as w:
        if w.getsampwidth() != 2: raise ValueError("Only 16-bit PCM WAV is supported")
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        if w.getnchannels() > 1: x = x.reshape(-1, w.getnchannels()).mean(1)
        return x, w.getframerate()

def to_16k(x, sr):
    if sr != 16000:
        g = math.gcd(sr, 16000); x = resample_poly(x, 16000 // g, sr // g).astype(np.float32)
    return x

def audio_quality(x):
    if len(x) < 8000: return "too_short"
    if np.sqrt((x ** 2).mean()) < 1e-3: return "silent"
    if (np.abs(x) > 0.99).mean() > 0.01: return "clipping"
    return "ok"
