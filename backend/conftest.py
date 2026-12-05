import sys, os
sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("DB_PATH", ":memory:")
os.environ.setdefault("MFA_ENCRYPTION_KEY", "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=")
os.environ.setdefault("YOLO_CONFIG_DIR", os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".config")))
