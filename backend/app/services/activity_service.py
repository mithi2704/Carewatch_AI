"""Temporal, visibility-aware motion analysis. This is not action recognition or fall detection."""
import cv2
import numpy as np


class ActivityTracker:
    """Robust frame-difference activity tracker with person-region focus and hysteresis.

    `persons` may be a count (backward compatible) or a list of detection dictionaries
    containing bbox=[x1,y1,x2,y2]. Motion is a coarse activity cue only.
    """
    def __init__(self, inactivity_s, motion_threshold=1.5, movement_confirm_frames=2):
        self.inact = float(inactivity_s)
        self.threshold = float(motion_threshold)
        self.confirm = max(1, int(movement_confirm_frames))
        self.prev, self.still_since, self.n = {}, {}, {}
        self.moving_count, self.smooth = {}, {}

    def reset(self, cam):
        self.prev.pop(cam, None); self.still_since.pop(cam, None)
        self.n.pop(cam, None); self.moving_count.pop(cam, None); self.smooth.pop(cam, None)

    def update(self, cam, bgr, persons, ts, boxes=None):
        gray = cv2.GaussianBlur(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (7, 7), 0)
        if isinstance(persons, (list, tuple)):
            boxes = [p.get("bbox") for p in persons if isinstance(p, dict) and p.get("bbox")]
            person_count = len(persons)
        else:
            person_count = int(persons or 0)
        previous = self.prev.get(cam)
        self.prev[cam] = gray
        self.n[cam] = self.n.get(cam, 0) + 1

        brightness = float(gray.mean()); contrast = float(gray.std())
        if brightness < 15:
            self.still_since.pop(cam, None)
            return {"state": "camera_obstructed", "brightness": round(brightness, 2), "contrast": round(contrast, 2), "visibility": "poor"}
        if previous is None or self.n[cam] < 5:
            return {"state": "insufficient_data", "visibility": "warming_up", "samples": self.n[cam]}
        if person_count <= 0:
            self.still_since.pop(cam, None)
            return {"state": "person_not_visible", "visibility": "person_not_detected"}

        # Ignore broad illumination/camera-wide changes by subtracting the median frame delta.
        delta = cv2.absdiff(gray, previous).astype(np.float32)
        global_shift = float(np.median(delta))
        corrected = np.maximum(delta - global_shift, 0)
        roi_values = []
        h, w = gray.shape[:2]
        for box in (boxes or []):
            try:
                x1, y1, x2, y2 = [int(v) for v in box]
                pad_x, pad_y = int((x2-x1)*0.12), int((y2-y1)*0.12)
                x1, x2 = max(0,x1-pad_x), min(w,x2+pad_x)
                y1, y2 = max(0,y1-pad_y), min(h,y2+pad_y)
                if x2-x1 >= 8 and y2-y1 >= 8:
                    roi_values.append(float(corrected[y1:y2, x1:x2].mean()))
            except (TypeError, ValueError):
                continue
        # When boxes are unavailable, retain a whole-frame fallback but label it accordingly.
        raw_motion = float(np.mean(roi_values)) if roi_values else float(corrected.mean())
        prior = self.smooth.get(cam, raw_motion)
        motion = 0.65 * prior + 0.35 * raw_motion
        self.smooth[cam] = motion
        is_moving = motion >= self.threshold
        self.moving_count[cam] = self.moving_count.get(cam, 0) + 1 if is_moving else 0
        if self.moving_count[cam] >= self.confirm:
            self.still_since.pop(cam, None)
            return {"state": "movement", "motion": round(motion, 3), "raw_motion": round(raw_motion, 3),
                    "motion_threshold": self.threshold, "motion_region": "person_roi" if roi_values else "frame_fallback",
                    "visibility": "usable"}
        t0 = self.still_since.setdefault(cam, ts)
        still = max(0.0, float(ts - t0))
        state = "no_movement" if still >= self.inact else "still_below_threshold"
        return {"state": state, "motion": round(motion, 3), "raw_motion": round(raw_motion, 3),
                "motion_threshold": self.threshold, "still_seconds": round(still, 2),
                "motion_region": "person_roi" if roi_values else "frame_fallback", "visibility": "usable"}
