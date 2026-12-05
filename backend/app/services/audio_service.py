import time, csv
import numpy as np

class AudioUnavailable(Exception): pass

# AudioSet display names -> CAREWATCH category. "Potential indicator" only; not validated for distress or medical use.
MAP = {"crying-like": ["Crying, sobbing", "Baby cry, infant cry"], "shouting-like": ["Shout", "Yell"],
       "screaming-like": ["Screaming"], "glass-breaking-like": ["Glass", "Shatter"], "impact-like": ["Thump, thud", "Smash, crash"]}
HOP = 0.48  # YAMNet frame hop in seconds

class AudioClassifier:
    URL = "https://tfhub.dev/google/yamnet/1"
    def __init__(s): s.m, s.names, s.err = None, None, None; s.last_latency_ms=None; s.last_inference_ts=None
    def load(s):
        if s.m: return
        try:
            import tensorflow_hub as hub
            m = hub.load(s.URL)
            path = m.class_map_path().numpy().decode()
            s.names = [r[2] for r in csv.reader(open(path))][1:]; s.m = m
        except Exception as e:
            s.err = str(e); raise AudioUnavailable(s.err)
    def analyze(s, x16, min_conf):
        s.load(); t0 = time.perf_counter()
        sc = s.m(x16)[0].numpy()
        res = []
        for cat, names in MAP.items():
            idx = [s.names.index(n) for n in names if n in s.names]
            if not idx: continue
            series = sc[:, idx].max(1); peak = float(series.max())
            res.append(dict(category=cat, confidence=peak, duration=round(float((series >= min_conf).sum() * HOP), 2)))
        best = max(res, key=lambda r: r["confidence"]) if res else None
        s.last_latency_ms=round((time.perf_counter() - t0) * 1000, 1); s.last_inference_ts=time.time()
        return best, s.last_latency_ms
    def status(s):
        return dict(name="Audio classifier (YAMNet)", version="tfhub google/yamnet/1",
                    status="loaded" if s.m else ("error: " + s.err if s.err else "not loaded"),
                    last_inference_ts=s.last_inference_ts, latency_ms=s.last_latency_ms,
                    interpretation="potential sound-event indicators; not a diagnosis")
