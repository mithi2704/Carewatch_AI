import os
try:
    from dotenv import load_dotenv; load_dotenv()
except ImportError:
    pass

if not os.getenv("YOLO_CONFIG_DIR"):
    _workspace_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    os.environ["YOLO_CONFIG_DIR"] = os.path.join(_workspace_root, ".config")

from dataclasses import dataclass, field

def _keys():
    out = {}
    for p in os.getenv("CAREWATCH_API_KEYS", "").split(","):
        if ":" in p:
            k, r = p.split(":", 1); out[k.strip()] = r.strip()
    return out

@dataclass
class Settings:
    api_keys: dict = field(default_factory=_keys)
    yolo_weights: str = os.getenv("YOLO_WEIGHTS", "yolov8n.pt")
    db_path: str = os.getenv("DB_PATH", "carewatch.db")
    gap_seconds: float = float(os.getenv("GAP_SECONDS", 300))
    window_seconds: float = float(os.getenv("CORRELATION_WINDOW_SECONDS", 120))
    audio_conf: float = float(os.getenv("AUDIO_CONF", 0.6))
    min_audio_seconds: float = float(os.getenv("MIN_AUDIO_EVENT_SECONDS", 0.96))
    person_conf: float = float(os.getenv("PERSON_CONF", 0.5))
    inactivity_seconds: float = float(os.getenv("INACTIVITY_SECONDS", 1800))
    observation_timeout_seconds: float = float(os.getenv("OBSERVATION_TIMEOUT_SECONDS", 600))
    activity_motion_threshold: float = float(os.getenv("ACTIVITY_MOTION_THRESHOLD", 1.5))
    activity_movement_confirm_frames: int = int(os.getenv("ACTIVITY_MOVEMENT_CONFIRM_FRAMES", 2))
    visitor_sensitivity: str = os.getenv("VISITOR_SENSITIVITY", "normal")  # low|normal|high

settings = Settings()
