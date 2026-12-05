"""Care Context Intelligence Engine: deterministic, explainable rules over normalized events.
Each model confidence is kept separate; priority comes from transparent rules, never summed scores."""
import itertools, time, uuid

DISTRESS = {"crying-like", "shouting-like", "screaming-like"}
_ids = itertools.count(1)

class Zone:
    def __init__(s):
        s.cam = s.mic = True
        s.cg_present = s.dep_present = None   # None = unknown (never "absent")
        s.absent_since = None; s.gap_id = None; s.inactivity_id = None; s.last_obs = None; s.stale_logged = False; s.stale_since = None

class CCIE:
    def __init__(s, cfg):
        s.cfg, s.zones, s.incidents, s.timeline, s.expected = cfg, {}, {}, [], []

    def _z(s, name): return s.zones.setdefault(name, Zone())
    def _log(s, ts, zone, kind, text, **d):
        s.timeline.append(dict(ts=ts, zone=zone, kind=kind, text=text, **d))
    def _new(s, ts, zone, pri, title, rule, why, ev, action, source="live"):
        i = dict(id=f"INC-{int(ts*1000)}-{uuid.uuid4().hex[:6]}", ts=ts, zone=zone, priority=pri, title=title, rules=[rule], why=why,
                 evidence=[ev] if ev else [], action=action, status="open", verified=False, source=source,
                 history=[dict(ts=ts, text="Created: " + why)])
        s.incidents[i["id"]] = i; return i
    def _note(s, inc, ts, text): inc["history"].append(dict(ts=ts, text=text))

    def coverage(s, zone):
        z = s._z(zone)
        if not z.cam: return "monitoring_unavailable"
        if z.gap_id and s.incidents[z.gap_id]["status"] != "resolved": return "care_gap"
        if z.cg_present: return "normal"
        return "unknown"

    def ingest(s, e):
        """Returns ids of incidents created/changed."""
        ts = e["ts"] if e.get("ts") is not None else time.time(); zone = e["zone"]; z = s._z(zone); t = e["type"]; touched = []
        if t == "device":
            cam = e["device"] == "camera"; up = bool(e["available"])
            if cam: z.cam = up
            else: z.mic = up
            s._log(ts, zone, "device", f"{e['device']} {'restored' if up else 'UNAVAILABLE'}")
            if cam and not up:   # Rule 6: unknown, never "absent"
                z.cg_present = z.dep_present = None; z.absent_since = None; z.stale_since = None; z.last_obs = None
                if z.gap_id:
                    g = s.incidents[z.gap_id]; s._note(g, ts, "Camera unavailable: coverage status unknown, absence timer paused"); touched.append(g["id"])
                touched.append(s._new(ts, zone, "low", f"Camera unavailable in {zone}", "R6",
                    "Monitoring unavailable. Missing sensor data is not evidence that anyone is absent.", None,
                    "Administrator: check the camera connection.")["id"])
        elif t == "presence":
            if not z.cam: s._log(ts, zone, "presence", "ignored: camera unavailable"); return touched
            if e.get("role") in (None, "unknown") or not e.get("verified"):
                s._log(ts, zone, "presence", "Role unknown: human verification required"); return touched
            if not e.get("quality_ok", True):
                s._log(ts, zone, "presence", "Observation quality insufficient; not used"); return touched
            freshness_limit = float(getattr(s.cfg, "observation_timeout_seconds", max(300.0, s.cfg.gap_seconds * 2)))
            pause_start = z.stale_since
            if pause_start is None and z.last_obs is not None and ts - z.last_obs > freshness_limit:
                pause_start = z.last_obs + freshness_limit
            if pause_start is not None:
                paused = max(0.0, ts - pause_start)
                if z.absent_since is not None:
                    z.absent_since += paused
                s._log(ts, zone, "sensor_quality", f"Fresh verified observation restored; absence timer paused for {paused:.1f}s during stale sensor interval")
            z.stale_since = None
            z.last_obs = ts
            z.stale_logged = False
            if e["role"] == "dependent": z.dep_present = bool(e["present"])
            elif e["present"]:
                if z.gap_id:
                    g = s.incidents.get(z.gap_id)
                    if g and g.get("status") != "resolved":
                        if "R7" not in g["rules"]: g["rules"].append("R7")
                        s._note(g, ts, "Coverage restored: assigned caregiver detected again after verified observation. History retained for review.")
                        touched.append(g["id"])
                    z.gap_id = None
                z.cg_present, z.absent_since = True, None
                if z.dep_present: s._log(ts, zone, "coverage", "R1: caregiver and dependent present, coverage NORMAL")
            else:
                z.cg_present = False
                if z.absent_since is None: z.absent_since = ts
        elif t == "audio":
            c = e.get("confidence") or 0; cat = e.get("category")
            if not z.mic: s._log(ts, zone, "audio", "ignored: microphone unavailable"); return touched
            if cat not in DISTRESS or c < s.cfg.audio_conf or (e.get("duration") or 0) < s.cfg.min_audio_seconds:
                s._log(ts, zone, "audio", f"{cat} ({c:.2f}) below threshold or not a distress-like category: logged only"); return touched
            ev = dict(type="audio", category=cat, ts=ts, confidence=c, model=e.get("model_version"))
            g = s.incidents.get(z.gap_id) if z.gap_id else None
            if g and g["status"] != "resolved" and ts - z.last_obs <= s.cfg.window_seconds:
                g["priority"] = "high"; g["rules"].append("R3"); g["evidence"].append(ev)
                g["why"] += f" Potential {cat} sound (model confidence {c:.2f}, uncalibrated) occurred in the same zone during the gap, within the {s.cfg.window_seconds:.0f}s window."
                g["action"] = "Urgent human review: check the camera feed and contact the caregiver. Not a confirmed emergency."
                s._note(g, ts, f"R3 correlation: priority raised to HIGH by {cat} ({c:.2f})"); touched.append(g["id"])
            else:
                iso = next((i for i in s.incidents.values() if "R4" in i["rules"] and i["zone"] == zone and i["status"] != "resolved" and ts - i["ts"] <= s.cfg.window_seconds), None)
                if iso: iso["evidence"].append(ev); touched.append(iso["id"])
                else: touched.append(s._new(ts, zone, "low", f"Potential {cat} sound (review)", "R4",
                    "Distress-like sound without an active care gap. Logged for review, not an emergency.", ev, "Review when convenient.")["id"])
        elif t == "visitor":
            tid = e.get("track_id")
            if any(i["rules"] == ["R5"] and i["evidence"] and i["evidence"][0].get("track_id") == tid for i in s.incidents.values()): return touched
            m = next((x for x in s.expected if not x.get("used") and x["start_ts"] <= ts <= x["end_ts"]), None)
            if m: m["used"] = True; s._log(ts, zone, "visitor", f"Visitor {tid} matched expected visitor '{m['name']}'")
            elif s.cfg.visitor_sensitivity == "low": s._log(ts, zone, "visitor", f"Unregistered visitor {tid} logged (sensitivity low)")
            else: touched.append(s._new(ts, zone, "medium" if s.cfg.visitor_sensitivity == "high" else "low", f"Unregistered visitor {tid}", "R5",
                f"Anonymous visitor {tid} detected outside every expected-visitor window.", dict(type="visitor", track_id=tid, ts=ts), "Family: confirm whether the visitor is expected.")["id"])
        elif t == "activity":
            st = e.get("state")
            if st != "no_movement":
                if st == "movement": z.inactivity_id = None
                s._log(ts, zone, "activity", f"state={st}: not treated as inactivity"); return touched
            existing=s.incidents.get(z.inactivity_id) if z.inactivity_id else None
            if existing and existing.get("status") != "resolved":
                return touched
            g = z.gap_id and s.incidents[z.gap_id]
            incident=s._new(ts, zone, "medium" if g else "low", f"Possible prolonged inactivity in {zone}", "R8",
                f"No movement observed for at least {s.cfg.inactivity_seconds:.0f}s with a clear view. This is not a medical assessment.", dict(type="activity", state=st, ts=ts), "Human review of the zone.")
            z.inactivity_id=incident["id"]; touched.append(incident["id"])
        return touched + s.tick(ts)

    def tick(s, now=None):
        now = time.time() if now is None else now; out = []
        for name, z in s.zones.items():
            if not (z.cam and z.dep_present and z.absent_since is not None): continue
            # A care gap requires fresh camera observations. A stalled stream must
            # produce UNKNOWN/coverage-unavailable semantics, never an absence alert.
            freshness_limit = float(getattr(s.cfg, "observation_timeout_seconds", max(300.0, s.cfg.gap_seconds * 2)))
            if z.last_obs is None or now - z.last_obs > freshness_limit:
                if z.stale_since is None and z.last_obs is not None:
                    z.stale_since = z.last_obs + freshness_limit
                if not getattr(z, "stale_logged", False):
                    s._log(now, name, "sensor_quality", "Observation stream stale; care-gap timer paused until fresh verified observations resume")
                    z.stale_logged = True
                continue
            if z.stale_since is not None:
                paused=max(0.0, now-z.stale_since)
                z.absent_since += paused
                s._log(now, name, "sensor_quality", f"Observation stream restored; care-gap timer resumed after {paused:.1f}s pause")
                z.stale_since=None
            z.stale_logged = False
            el = now - z.absent_since
            if el < s.cfg.gap_seconds: continue
            if z.gap_id is None:   # duplicate prevention: one incident per ongoing gap
                i = s._new(now, name, "medium", f"Care gap in {name}", "R2",
                    f"Dependent observed; assigned caregiver not detected for {el:.0f}s (threshold {s.cfg.gap_seconds:.0f}s).",
                    dict(type="presence", absent_seconds=el, ts=now), "Review the zone and contact the caregiver.")
                z.gap_id = i["id"]; out.append(i["id"])
        return out

    def act(s, iid, action, by, note="", confirmed=False):
        i = s.incidents[iid]
        i["status"] = {"acknowledge": "ack", "resolve": "resolved"}[action]
        if action == "resolve": i["verified"] = bool(confirmed)
        s._note(i, time.time(), f"{action} by {by}" + (f": {note}" if note else "")); return i


    def export_state(s):
        return {
            "zones": {name: vars(z).copy() for name,z in s.zones.items()},
            "incidents": s.incidents,
            "timeline": s.timeline[-2000:],
            "expected": s.expected
        }

    def restore_state(s, state):
        if not isinstance(state, dict): return
        s.zones = {}
        for name, values in (state.get("zones") or {}).items():
            z=Zone()
            for key,value in values.items():
                if hasattr(z,key): setattr(z,key,value)
            s.zones[name]=z
        s.incidents = state.get("incidents") or {}
        s.timeline = (state.get("timeline") or [])[-2000:]
        s.expected = state.get("expected") or []
