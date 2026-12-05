import json, os, time, logging, threading, secrets, urllib.request, urllib.error
from contextlib import asynccontextmanager
from collections import defaultdict, deque
import numpy as np, cv2
from fastapi.middleware.cors import CORSMiddleware
from fastapi import FastAPI, Depends, Header, HTTPException, UploadFile, File, Form, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import RedirectResponse
from app.config import settings
from app.models.event_models import EventIn, RoleAssign, ExpectedVisitor
from app.services.ccie_engine import CCIE
from app.services.person_detection import PersonDetector, ModelUnavailable
from app.services.audio_service import AudioClassifier, AudioUnavailable
from app.services.activity_service import ActivityTracker
from app.services.preprocessing import frame_quality, decode_wav, to_16k, audio_quality
from app.database.repositories import Repo
from app.services.security_service import SecurityStore
from app.services.camera_monitor import CameraManager
from app.services.microphone_monitor import MicrophoneManager
from app.services.email_service import send_email
from app.services.tenant_guard import enforce_household_database

logging.basicConfig(level=logging.INFO, format='{"t":"%(asctime)s","lvl":"%(levelname)s","msg":"%(message)s"}')
log = logging.getLogger("carewatch")
app = FastAPI(title="CAREWATCH AI backend")
_origins=[x.strip() for x in os.getenv("CORS_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000").split(",") if x.strip()]
app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_methods=["GET","POST","OPTIONS"], allow_headers=["Authorization","Content-Type"])
if os.getenv("ENVIRONMENT","development") == "production" and os.getenv("TRUSTED_HOSTS","").strip():
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[x.strip() for x in os.getenv("TRUSTED_HOSTS","").split(",") if x.strip()])
ccie, repo = CCIE(settings), Repo(settings.db_path)
security_store = SecurityStore(settings.db_path, float(os.getenv("SESSION_HOURS", "8")), os.getenv("MFA_ENCRYPTION_KEY", ""))
login_attempts = defaultdict(deque)
login_attempt_lock = threading.Lock()
auth_flow_attempts = defaultdict(deque)
auth_flow_lock = threading.Lock()
detectors, audio, activity = {}, AudioClassifier(), ActivityTracker(settings.inactivity_seconds, settings.activity_motion_threshold, settings.activity_movement_confirm_frames)
roles = {}                       # (zone, track_id) -> role, set by administrator
verified_roles = defaultdict(set)  # zone -> roles that have been assigned at least once
sockets, hits = [], defaultdict(deque)
camera_manager, microphone_manager = CameraManager(), MicrophoneManager()
preview_frames = {}  # latest annotated JPEG per camera; memory-only, never persisted
loop = None
engine_lock = threading.RLock()
ws_tickets = {}
ws_ticket_lock = threading.Lock()
notification_lock=threading.Lock()
notification_queued=set()

def persist_engine():
    with engine_lock:
        repo.put_state("ccie", ccie.export_state())
        repo.put_state("roles", [{"zone":z,"track_id":t,"role":r} for (z,t),r in roles.items()])
        repo.put_state("verified_roles", {z:list(v) for z,v in verified_roles.items()})

def ingest_event(event):
    with engine_lock:
        touched=ccie.ingest(event)
        persist_engine()
        return touched

def send_notification(incident):
    """Optional webhook, SMTP email and Twilio SMS adapters; no provider is assumed configured."""
    delivered=[]; failures=[]
    payload_obj={"event":"carewatch.incident","incident":incident}
    url=os.getenv("NOTIFICATION_WEBHOOK_URL","").strip()
    if url:
        payload=json.dumps(payload_obj).encode()
        for attempt in range(3):
            try:
                secret=os.getenv("NOTIFICATION_WEBHOOK_SECRET","")
                headers={"Content-Type":"application/json","X-Carewatch-Event":"incident.updated"}
                if secret:
                    import hmac, hashlib
                    headers["X-Carewatch-Signature"]="sha256="+hmac.new(secret.encode(),payload,hashlib.sha256).hexdigest()
                if os.getenv("ENVIRONMENT","development")=="production" and not url.lower().startswith("https://"):
                    raise ValueError("Production notification webhook must use HTTPS")
                req=urllib.request.Request(url,data=payload,headers=headers,method="POST")
                with urllib.request.urlopen(req,timeout=6) as response:
                    if 200 <= response.status < 300: delivered.append("webhook"); break
            except Exception as exc:
                log.warning("Webhook attempt %s failed: %s",attempt+1,type(exc).__name__)
                if attempt==2: failures.append("webhook")
                time.sleep(.4*(attempt+1))
    recipients=[x.strip() for x in os.getenv("NOTIFICATION_EMAIL_TO","").split(",") if x.strip()]
    for recipient in recipients:
        try:
            accepted = send_email(recipient, f"CAREWATCH {incident.get('priority','').upper()} incident — {incident.get('zone','zone')}",
                                  "A care-monitoring indicator requires human review.\n\n"+json.dumps(incident,indent=2,default=str)+"\n\nThis is an automated indicator, not proof of harm.")
            if accepted:
                delivered.append("email_accepted_by_smtp")
            else:
                failures.append("email")
        except Exception as exc:
            log.warning("Notification email failed: %s",type(exc).__name__); failures.append("email")
    sms_to=[x.strip() for x in os.getenv("NOTIFICATION_SMS_TO","").split(",") if x.strip()]
    sid=os.getenv("TWILIO_ACCOUNT_SID",""); token=os.getenv("TWILIO_AUTH_TOKEN",""); from_no=os.getenv("TWILIO_FROM","")
    if sms_to and sid and token and from_no:
        import base64, urllib.parse
        msg=f"CAREWATCH {incident.get('priority','').upper()} indicator in {incident.get('zone','zone')}. Please review the app. Not proof of harm."
        for number in sms_to:
            try:
                data=urllib.parse.urlencode({"To":number,"From":from_no,"Body":msg}).encode()
                auth_header=base64.b64encode(f"{sid}:{token}".encode()).decode()
                req=urllib.request.Request(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",data=data,headers={"Authorization":"Basic "+auth_header},method="POST")
                with urllib.request.urlopen(req,timeout=8) as response:
                    if 200 <= response.status < 300: delivered.append("sms_accepted_by_provider")
                    else: failures.append("sms")
            except Exception as exc:
                log.warning("SMS provider request failed: %s",type(exc).__name__); failures.append("sms")
    # SMTP/Twilio success means the provider accepted the request, not that a human read it.
    repo.put("notification_delivery",incident["id"],{"incident_id":incident["id"],"status":"accepted_by_provider" if delivered and not failures else "partial" if delivered else "failed" if failures else "not_configured","channels":delivered,"failed_channels":failures,"ts":time.time()})

def queue_notification(incident):
    iid=incident.get("id")
    if incident.get("priority") not in ("medium","high") or incident.get("status")!="open" or not iid: return
    with notification_lock:
        if iid in notification_queued: return
        notification_queued.add(iid)
    threading.Thread(target=send_notification,args=(incident.copy(),),daemon=True).start()


def auth(allowed):
    def dep(authorization: str = Header(None)):
        token = (authorization or "").removeprefix("Bearer ").strip()
        if not token: raise HTTPException(401, "Authentication required")
        user = security_store.session_user(token)
        if user:
            role = user["role"]
            if role not in allowed: raise HTTPException(403, f"Role '{role}' not permitted")
            bucket = "session:" + user["id"]
        else:
            # Legacy role API keys are retained for local/device integrations only.
            # Production deployments must explicitly opt in to this compatibility path.
            allow_legacy = os.getenv("ALLOW_LEGACY_API_KEYS", "true" if os.getenv("ENVIRONMENT","development") != "production" else "false").lower() == "true"
            role = settings.api_keys.get(token) if allow_legacy else None
            if not role: raise HTTPException(401, "Invalid, expired or missing session")
            if role not in allowed: raise HTTPException(403, f"Role '{role}' not permitted")
            bucket = "key:" + token
        q = hits[bucket]; now = time.time()
        while q and now - q[0] > 60: q.popleft()
        if len(q) >= 300: raise HTTPException(429, "Rate limit exceeded")
        q.append(now)
        return role
    return dep

async def broadcast_event(payload):
    message=json.dumps(payload,default=str)
    for ws in list(sockets):
        try: await ws.send_text(message)
        except Exception:
            if ws in sockets: sockets.remove(ws)

async def publish(ids):
    for i in set(ids):
        with engine_lock:
            inc = ccie.incidents.get(i)
            if not inc: continue
            inc=dict(inc)
            repo.put("incident", i, inc)
            repo.put("event", f"{time.time_ns()}-{i}", {"type":"incident.updated","incident":inc,"ts":time.time()})
        queue_notification(inc)
        await broadcast_event({"type":"incident.updated","incident":inc})


def process_camera_frame(camera_id, zone, img, ts):
    """Runs in camera worker thread; all stored events are metadata only."""
    ok, why = frame_quality(img)
    if not ok:
        with engine_lock:
            ccie._log(ts, zone, "presence", f"poor frame ({why}): no inference made")
            persist_engine()
        return
    with engine_lock:
        det = detectors.setdefault(camera_id, PersonDetector(settings.yolo_weights))
    dets = det.detect(img, camera_id, zone, settings.person_conf)
    annotated=img.copy()
    for item in dets:
        x1,y1,x2,y2=[int(v) for v in item.get("bbox",[0,0,0,0])]
        cv2.rectangle(annotated,(x1,y1),(x2,y2),(40,190,170),2)
        cv2.putText(annotated,f"{item.get('track_id') or 'person'} · {item.get('confidence',0):.2f}",(x1,max(18,y1-7)),cv2.FONT_HERSHEY_SIMPLEX,.5,(40,190,170),1,cv2.LINE_AA)
    ok_jpg,jpg=cv2.imencode(".jpg",annotated,[int(cv2.IMWRITE_JPEG_QUALITY),75])
    if ok_jpg: preview_frames[camera_id]=(time.time(),jpg.tobytes())
    with engine_lock:
        tracking_events = list(det.tracking_events)
        role_snapshot = {(zone, d.get("track_id")): roles.get((zone, d.get("track_id")), "unknown") for d in dets}
        verified_snapshot = set(verified_roles[zone])
        for track_event in tracking_events:
            ccie._log(track_event["ts"], zone, "tracking", track_event["type"] + " " + track_event["track_id"])
        if tracking_events: persist_engine()
    for track_event in tracking_events:
        repo.put("tracking", f"{track_event['track_id']}-{track_event['ts']}", track_event)
    for d in dets:
        d["assigned_role"] = role_snapshot.get((zone, d["track_id"]), "unknown")
        d["status"] = "verified" if d["assigned_role"] != "unknown" else "human verification required"
        repo.put("detection", d["event_id"], d)
    touched=[]
    for r in verified_snapshot:
        if r in ("caregiver","dependent"):
            touched += ingest_event(dict(type="presence",zone=zone,ts=ts,role=r,verified=True,quality_ok=True,present=any(d["assigned_role"]==r for d in dets)))
    st=activity.update(camera_id,img,dets,ts)
    if st["state"] in ("no_movement","movement"):
        touched += ingest_event(dict(type="activity",zone=zone,ts=ts,state=st["state"]))
    activity_record=dict(ts=ts,zone=zone,**st)
    repo.put("activity",f"{camera_id}-{ts}",activity_record)
    if loop:
        import asyncio
        if dets: asyncio.run_coroutine_threadsafe(broadcast_event({"type":"detection.batch","camera_id":camera_id,"zone":zone,"detections":dets,"ts":ts}),loop)
        asyncio.run_coroutine_threadsafe(broadcast_event({"type":"activity.updated","activity":activity_record}),loop)
        if touched: asyncio.run_coroutine_threadsafe(publish(touched),loop)

def process_microphone_chunk(zone, samples, sample_rate, ts):
    x=to_16k(np.asarray(samples,dtype=np.float32),sample_rate)
    q=audio_quality(x)
    if q!="ok": return
    best,ms=audio.analyze(x,settings.audio_conf)
    if not best: return
    best.update(ts=ts,zone=zone,audio_quality=q,model_version="yamnet/1",latency_ms=ms,
                passed_threshold=best["confidence"]>=settings.audio_conf and best["duration"]>=settings.min_audio_seconds,
                interpretation="potential sound-event indicator; not a diagnosis")
    repo.put("audio",f"{zone}-{ts}",best)
    touched=ingest_event(dict(type="audio",zone=zone,ts=ts,category=best["category"],
        confidence=best["confidence"],duration=best["duration"],model_version="yamnet/1"))
    if loop:
        import asyncio
        asyncio.run_coroutine_threadsafe(broadcast_event({"type":"audio.indicator","event":best}),loop)
        if touched: asyncio.run_coroutine_threadsafe(publish(touched),loop)

@asynccontextmanager
async def app_lifespan(application):
    global loop
    import asyncio
    loop=asyncio.get_running_loop()
    enforce_household_database(settings.db_path, os.getenv("ENVIRONMENT", "development"))
    state=repo.get_state("ccie")
    with engine_lock:
        ccie.restore_state(state or {})
        for item in repo.get_state("roles",[]) or []:
            roles[(item["zone"],item["track_id"])]=item["role"]
        for zone, assigned in (repo.get_state("verified_roles",{}) or {}).items():
            verified_roles[zone].update(assigned)
    # Bootstrap only the first administrator. The password is never stored in plaintext.
    security_store.bootstrap_admin(os.getenv("BOOTSTRAP_ADMIN_EMAIL", ""), os.getenv("BOOTSTRAP_ADMIN_PASSWORD", ""))
    try:
        yield
    finally:
        camera_manager.shutdown()
        microphone_manager.shutdown()

# Assign the lifespan handler after all monitoring services and persistence objects exist.
app.router.lifespan_context = app_lifespan

@app.get("/api/health")
def health(): return {"status": "ok", "time": time.time()}

@app.get("/api/tenant/info")
def tenant_info(role=Depends(auth({"admin"}))):
    return {"household_id": os.getenv("HOUSEHOLD_ID", "local-development"), "isolation_mode": "one-household-per-deployment", "shared_multi_tenant_database": False}

@app.middleware("http")
async def security_headers(request: Request, call_next):
    if os.getenv("ENVIRONMENT", "development") == "production" and request.url.path not in ("/api/health", "/api/health/ready"):
        forwarded = request.headers.get("x-forwarded-proto", request.url.scheme)
        if forwarded != "https":
            https_url = request.url.replace(scheme="https")
            return RedirectResponse(str(https_url), status_code=308)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cache-Control"] = response.headers.get("Cache-Control", "no-store")
    if os.getenv("ENVIRONMENT", "development") == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response

@app.post("/api/auth/login")
def account_login(payload: dict, request: Request):
    email = str(payload.get("email", "")).strip().lower()
    password = str(payload.get("password", ""))
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    with login_attempt_lock:
        bucket = login_attempts[ip]
        while bucket and now - bucket[0] > 300: bucket.popleft()
        if len(bucket) >= 10: raise HTTPException(429, "Too many login attempts; try again in five minutes")
        bucket.append(now)
    user = security_store.authenticate(email, password)
    if not user:
        security_store.audit("anonymous", "login_failed", email, f"source={ip}")
        raise HTTPException(401, "Invalid email or password")
    if os.getenv("REQUIRE_VERIFIED_EMAIL", "false" if os.getenv("ENVIRONMENT", "development") != "production" else "true").lower() == "true" and not security_store.is_email_verified(user["id"]):
        raise HTTPException(403, "Verify your email address before signing in")
    with login_attempt_lock:
        login_attempts[ip].clear()
    if security_store.mfa_status(user["id"]):
        mfa_code = str(payload.get("mfa_code", payload.get("recovery_code", "")))
        if not mfa_code or not security_store.verify_mfa(user["id"], mfa_code):
            raise HTTPException(401, detail={"message":"A valid authenticator or recovery code is required", "mfa_required":True})
    token = security_store.create_session(user["id"])
    security_store.audit(user["id"], "login", email, f"source={ip};mfa={security_store.mfa_status(user['id'])}")
    return {"access_token": token, "token_type": "bearer", "expires_in": security_store.session_seconds,
            "user": user}

def _account_from_header(authorization):
    token = (authorization or "").removeprefix("Bearer ").strip()
    user = security_store.session_user(token) if token else None
    if not user: raise HTTPException(401, "A valid account session is required")
    return user

def limit_auth_flow(request: Request):
    ip=request.client.host if request.client else "unknown"; now=time.time()
    with auth_flow_lock:
        bucket=auth_flow_attempts[ip]
        while bucket and now-bucket[0]>600: bucket.popleft()
        if len(bucket)>=8: raise HTTPException(429,"Too many account recovery requests; try again later")
        bucket.append(now)


@app.post("/api/auth/request-verification")
def request_email_verification(payload: dict, request: Request):
    limit_auth_flow(request)
    email=str(payload.get("email", "")).strip().lower()
    user=security_store.user_by_email(email)
    # Same response for unknown and known addresses to reduce account enumeration.
    response={"accepted":True,"message":"If the account exists, a verification message will be sent."}
    if not user or security_store.is_email_verified(user["id"]): return response
    token=security_store.issue_auth_token(user["id"], "email_verify", 86400)
    base=os.getenv("FRONTEND_BASE_URL", "http://localhost:5500").rstrip("/")
    body=(f"Hello {user['display_name']},\n\nVerify your CAREWATCH AI email using this one-time token within 24 hours:\n{token}\n\nSubmit it to POST {os.getenv('PUBLIC_API_URL','http://localhost:8000')}/api/auth/verify-email with JSON {{\"token\":\"...\"}}.\n\nIf you did not request this, ignore this message.")
    try:
        sent=send_email(email, "Verify your CAREWATCH AI account", body)
    except Exception as exc:
        log.warning("Verification email delivery failed: %s", type(exc).__name__); sent=False
    if os.getenv("ENVIRONMENT", "development") != "production" and not sent: response["development_token"]=token
    return response

@app.post("/api/auth/verify-email")
def verify_email(payload: dict):
    uid=security_store.consume_auth_token(str(payload.get("token", "")), "email_verify")
    if not uid: raise HTTPException(400, "Verification token is invalid, expired or already used")
    security_store.mark_email_verified(uid)
    security_store.audit(uid, "email_verified", uid)
    return {"verified":True}

@app.post("/api/auth/request-password-reset")
def request_password_reset(payload: dict, request: Request):
    limit_auth_flow(request)
    email=str(payload.get("email", "")).strip().lower()
    user=security_store.user_by_email(email)
    response={"accepted":True,"message":"If the account exists, a password reset message will be sent."}
    if not user: return response
    token=security_store.issue_auth_token(user["id"], "password_reset", 1800)
    body=(f"A password reset was requested for your CAREWATCH AI account.\n\nUse this one-time token within 30 minutes:\n{token}\n\nSubmit it to POST {os.getenv('PUBLIC_API_URL','http://localhost:8000')}/api/auth/reset-password with JSON containing token and new_password.\n\nIf you did not request this, ignore this message.")
    try: sent=send_email(email, "CAREWATCH AI password reset", body)
    except Exception as exc:
        log.warning("Password reset email delivery failed: %s", type(exc).__name__); sent=False
    if os.getenv("ENVIRONMENT", "development") != "production" and not sent: response["development_token"]=token
    return response

@app.post("/api/auth/reset-password")
def reset_password(payload: dict):
    try: ok=security_store.reset_password_with_token(str(payload.get("token", "")), str(payload.get("new_password", "")))
    except ValueError as exc: raise HTTPException(422, str(exc))
    if not ok: raise HTTPException(400, "Reset token is invalid, expired or already used")
    security_store.audit("system", "password_reset", "account", "All active sessions revoked")
    return {"reset":True,"sessions_revoked":True}

@app.get("/api/auth/mfa/status")
def account_mfa_status(authorization: str = Header(None)):
    user = _account_from_header(authorization)
    return {"enabled":security_store.mfa_status(user["id"])}

@app.post("/api/auth/mfa/setup")
def account_mfa_setup(authorization: str = Header(None)):
    user = _account_from_header(authorization)
    try: result = security_store.begin_mfa(user["id"])
    except ValueError as exc: raise HTTPException(503, str(exc))
    security_store.audit(user["id"], "mfa_setup_started", user["email"])
    return result

@app.post("/api/auth/mfa/confirm")
def account_mfa_confirm(payload: dict, authorization: str = Header(None)):
    user = _account_from_header(authorization)
    recovery = security_store.confirm_mfa(user["id"], str(payload.get("code", "")))
    if recovery is None: raise HTTPException(400, "Authenticator code is invalid or setup has expired")
    security_store.audit(user["id"], "mfa_enabled", user["email"])
    return {"enabled":True,"sessions_revoked":True,"recovery_codes":recovery,"warning":"Save these recovery codes now. They are shown only once. Sign in again with MFA."}

@app.post("/api/auth/mfa/disable")
def account_mfa_disable(payload: dict, authorization: str = Header(None)):
    user = _account_from_header(authorization)
    if not security_store.disable_mfa(user["id"], str(payload.get("code", ""))):
        raise HTTPException(400, "MFA code or recovery code is invalid")
    security_store.audit(user["id"], "mfa_disabled", user["email"])
    return {"disabled":True,"sessions_revoked":True}

@app.post("/api/auth/logout")
def account_logout(authorization: str = Header(None)):
    token = (authorization or "").removeprefix("Bearer ").strip()
    user = security_store.session_user(token) if token else None
    if not user: raise HTTPException(401, "Invalid or expired session")
    security_store.revoke_session(token)
    security_store.audit(user["id"], "logout", user["email"])
    return {"logged_out": True}

@app.get("/api/auth/me")
def account_me(role=Depends(auth({"admin","family","caregiver","service"})), authorization: str = Header(None)):
    token = (authorization or "").removeprefix("Bearer ").strip()
    user = security_store.session_user(token)
    if not user: return {"role": role, "authentication": "legacy_api_key"}
    return {"user": user, "authentication": "session"}

@app.post("/api/auth/change-password")
def account_change_password(payload: dict, authorization: str = Header(None)):
    token = (authorization or "").removeprefix("Bearer ").strip()
    user = security_store.session_user(token) if token else None
    if not user: raise HTTPException(401, "A valid account session is required")
    try:
        ok = security_store.change_password(user["id"], str(payload.get("current_password","")),
                                            str(payload.get("new_password","")))
    except ValueError as exc: raise HTTPException(422, str(exc))
    if not ok: raise HTTPException(400, "Current password is incorrect")
    security_store.audit(user["id"], "password_changed", user["email"], "All existing sessions revoked")
    return {"changed": True, "sessions_revoked": True, "note": "Sign in again with the new password."}

@app.get("/api/health/ready")
def readiness():
    try:
        repo.get_state("ccie", {})
        return {"status":"ready","database":"reachable","time":time.time()}
    except Exception:
        raise HTTPException(503, "Database unavailable")

@app.post("/api/admin/users")
def create_account(payload: dict, role=Depends(auth({"admin"}))):
    try:
        user = security_store.create_user(payload.get("email",""), payload.get("display_name",""),
                                          payload.get("role",""), payload.get("password",""))
    except ValueError as exc: raise HTTPException(422, str(exc))
    except Exception as exc:
        if "UNIQUE" in str(exc).upper(): raise HTTPException(409, "An account with this email already exists")
        raise
    security_store.audit("admin", "user_created", user["id"], f"role={user['role']}")
    verify_token=security_store.issue_auth_token(user["id"], "email_verify", 86400)
    try:
        send_email(user["email"], "Verify your CAREWATCH AI account",
                   f"Your account was created. Verification token (valid 24 hours): {verify_token}\nPOST /api/auth/verify-email with {{\"token\":\"...\"}}.")
    except Exception as exc: log.warning("Account verification email delivery failed: %s", type(exc).__name__)
    if os.getenv("ENVIRONMENT", "development") != "production" and not os.getenv("SMTP_HOST"):
        user["development_verification_token"]=verify_token
    return user

@app.get("/api/admin/users")
def list_accounts(role=Depends(auth({"admin"}))):
    return {"users": security_store.list_users()}

@app.post("/api/admin/users/{user_id}/disable")
def disable_account(user_id: str, role=Depends(auth({"admin"}))):
    if security_store.would_remove_last_admin(user_id):
        raise HTTPException(409, "Cannot disable the last enabled administrator")
    if not security_store.set_enabled(user_id, False): raise HTTPException(404, "Unknown user")
    security_store.audit("admin", "user_disabled", user_id)
    return {"disabled": True, "sessions_revoked": True}

@app.post("/api/admin/users/{user_id}/enable")
def enable_account(user_id: str, role=Depends(auth({"admin"}))):
    if not security_store.set_enabled(user_id, True): raise HTTPException(404, "Unknown user")
    security_store.audit("admin", "user_enabled", user_id)
    return {"enabled": True}

@app.post("/api/privacy/consent")
def record_privacy_consent(payload: dict, role=Depends(auth({"admin","family"}))):
    if not isinstance(payload.get("granted"), bool):
        raise HTTPException(422, "granted must be a boolean")
    try:
        security_store.record_consent(str(payload.get("subject","")), str(payload.get("purpose","")),
                                      payload["granted"], role, str(payload.get("note","")))
    except ValueError as exc: raise HTTPException(422, str(exc))
    security_store.audit(role, "consent_recorded", payload.get("subject"), f"purpose={payload.get('purpose')}; granted={bool(payload.get('granted'))}")
    return {"recorded": True}

@app.get("/api/privacy/consent")
def get_privacy_consent(role=Depends(auth({"admin","family"}))):
    return {"records": security_store.consents()}

@app.get("/api/admin/security/audit")
def security_audit(role=Depends(auth({"admin"})), limit: int = 200):
    return {"records": security_store.audit_rows(limit)}

@app.post("/api/admin/privacy/retention")
def run_retention(payload: dict, role=Depends(auth({"admin"}))):
    try: days = int(payload.get("telemetry_days", 90))
    except (TypeError, ValueError): raise HTTPException(422, "telemetry_days must be an integer")
    if days < 7 or days > 3650: raise HTTPException(422, "telemetry_days must be between 7 and 3650")
    cutoff = time.time() - days * 86400
    removed = repo.purge_older_than(["detection","audio","activity","tracking","event"], cutoff)
    security_store.audit("admin", "retention_run", "telemetry", f"days={days}; records_deleted={removed}")
    return {"completed": True, "telemetry_days": days, "records_deleted": removed,
            "retained": ["incidents","security_audit","consent_records","CCIE state"]}


def _coverage_snapshot():
    now=time.time(); out={}
    with engine_lock:
        for zone, state in ccie.zones.items():
            age=None if state.last_obs is None else max(0.0, now-state.last_obs)
            fresh=age is not None and age <= settings.observation_timeout_seconds and state.cam
            status=ccie.coverage(zone) if fresh else ("monitoring_unavailable" if not state.cam else "unknown_stale_observations")
            out[zone]={"status":status,"observation_fresh":fresh,"last_observation_age_seconds":round(age,1) if age is not None else None,
                       "camera_available":state.cam,"microphone_available":state.mic}
    return out

@app.get("/api/ccie/coverage")
def ccie_coverage(role=Depends(auth({"admin", "family"}))):
    return _coverage_snapshot()

@app.get("/api/ai/evaluation")
def ai_evaluation(role=Depends(auth({"admin"}))):
    root=os.path.join(os.path.dirname(__file__), "eval")
    result={"detection": {"status":"Not evaluated"}, "audio": {"status":"Not evaluated"}, "tracking": {"status":"Not evaluated"}}
    for key, filename in (("detection","results.json"),("audio","audio_results.json"),("tracking","tracking_results.json")):
        path=os.path.join(root,filename)
        if os.path.isfile(path):
            with open(path,encoding="utf-8") as f: result[key]=json.load(f)
    return result

@app.get("/api/ai/status")
def ai_status(role=Depends(auth({"admin", "family", "caregiver", "service"}))):
    ev = os.path.join(os.path.dirname(__file__), "eval", "results.json")
    evaluation = json.load(open(ev, encoding="utf-8")) if os.path.exists(ev) else {"status": "Not evaluated"}
    model_status = [d.status() for d in detectors.values()]
    if not model_status: model_status.append(PersonDetector(settings.yolo_weights).status())
    model_status.append(audio.status())
    return {"mode": "live", "models": model_status,
            "ccie": {"status": "running", "gap_seconds": settings.gap_seconds, "window_seconds": settings.window_seconds},
            "devices": {z: {"camera": zstate.cam, "microphone": zstate.mic} for z, zstate in ccie.zones.items()}, "monitoring": {"cameras": camera_manager.status(), "microphones": microphone_manager.status()}, "evaluation": evaluation, "coverage": _coverage_snapshot(), "intelligence": {"observation_timeout_seconds": settings.observation_timeout_seconds, "activity_motion_threshold": settings.activity_motion_threshold, "activity_movement_confirm_frames": settings.activity_movement_confirm_frames, "safety_note": "Care-gap decisions require fresh verified observations; motion is not fall detection."}}

@app.post("/api/setup/roles")
def assign(r: RoleAssign, role=Depends(auth({"admin"}))):
    roles[(r.zone, r.track_id)] = r.role; verified_roles[r.zone].add(r.role); persist_engine()
    security_store.audit("admin", "role_assignment", r.zone, f"anonymous_track={r.track_id}; role={r.role}")
    return {"assigned": True, "note": "Track IDs can change after a person leaves the view; re-verify when needed."}

@app.post("/api/setup/expected-visitors")
def expected(v: ExpectedVisitor, role=Depends(auth({"admin", "family"}))):
    if v.end_ts <= v.start_ts: raise HTTPException(422, "end_ts must be after start_ts")
    ccie.expected.append(v.model_dump()); persist_engine(); return {"ok": True}

@app.post("/api/camera/frame")
async def camera_frame(zone: str = Form(...), camera_id: str = Form(...), file: UploadFile = File(...), role=Depends(auth({"admin", "service"}))):
    img = cv2.imdecode(np.frombuffer(await file.read(), np.uint8), cv2.IMREAD_COLOR)
    if img is None: raise HTTPException(422, "Not a decodable image")
    ts = time.time(); ok, why = frame_quality(img)
    if not ok:
        ccie._log(ts, zone, "presence", f"poor frame ({why}): no inference made")
        return {"quality": why, "detections": [], "note": "Poor frames are never treated as absence."}
    det = detectors.setdefault(camera_id, PersonDetector(settings.yolo_weights))
    try: dets = det.detect(img, camera_id, zone, settings.person_conf)
    except ModelUnavailable as e: raise HTTPException(503, f"Person model unavailable: {e}")
    for d in dets:
        d["assigned_role"] = roles.get((zone, d["track_id"]), "unknown")
        d["status"] = "verified" if d["assigned_role"] != "unknown" else "human verification required"
        repo.put("detection", d["event_id"], d)
    touched = []
    for r in verified_roles[zone]:   # absence is only inferred for roles an admin has verified in this zone
        if r in ("caregiver", "dependent"):
            touched += ingest_event(dict(type="presence", zone=zone, ts=ts, role=r, verified=True, quality_ok=True, present=any(d["assigned_role"] == r for d in dets)))
    st = activity.update(camera_id, img, dets, ts)
    if st["state"] in ("no_movement","movement"): touched += ingest_event(dict(type="activity", zone=zone, ts=ts, state=st["state"]))
    await publish(touched); repo.put("activity", f"{camera_id}-{ts}", dict(ts=ts, zone=zone, **st))
    await broadcast_event({"type":"detection.batch","camera_id":camera_id,"zone":zone,"detections":dets,"ts":ts})
    await broadcast_event({"type":"activity.updated","activity":dict(ts=ts,zone=zone,**st)})
    return {"quality": "ok", "detections": dets, "tracking_events": det.tracking_events, "activity": st, "coverage": ccie.coverage(zone)}

@app.post("/api/audio/analyze")
async def audio_analyze(zone: str = Form(...), file: UploadFile = File(...), role=Depends(auth({"admin", "service"}))):
    try: x, sr = decode_wav(await file.read())
    except Exception as e: raise HTTPException(422, f"Invalid WAV: {e}")
    x = to_16k(x, sr); q = audio_quality(x)
    if q != "ok": return {"audio_quality": q, "event": None, "note": "Not analysed; quality check failed."}
    try: best, ms = audio.analyze(x, settings.audio_conf)
    except AudioUnavailable as e: raise HTTPException(503, f"Audio model unavailable: {e}")
    if best is None: return {"audio_quality": q, "event": None}
    best.update(ts=time.time(), zone=zone, audio_quality=q, model_version="yamnet/1", latency_ms=ms,
                passed_threshold=best["confidence"] >= settings.audio_conf and best["duration"] >= settings.min_audio_seconds)
    repo.put("audio", f"{zone}-{best['ts']}", best)
    touched = ingest_event(dict(type="audio", zone=zone, ts=best["ts"], category=best["category"], confidence=best["confidence"], duration=best["duration"], model_version="yamnet/1"))
    await publish(touched); await broadcast_event({"type":"audio.indicator","event":best}); return {"event": best, "incidents": touched}

@app.post("/api/events")
async def post_event(e: EventIn, role=Depends(auth({"admin", "service"}))):
    t = ingest_event({**e.model_dump(), "ts": e.ts or time.time()}); await publish(t); return {"incidents": t}

@app.post("/api/ccie/evaluate")
async def evaluate(role=Depends(auth({"admin", "service"}))):
    with engine_lock:
        t = ccie.tick(); persist_engine()
        coverage=_coverage_snapshot()
    await publish(t); return {"created": t, "coverage": coverage}

@app.get("/api/incidents")
def incidents(role=Depends(auth({"admin", "family"}))):
    with engine_lock: return [dict(x) for x in ccie.incidents.values()] or repo.all("incident")
@app.get("/api/detections")
def detections(role=Depends(auth({"admin"}))): return repo.all("detection")
@app.get("/api/activity/events")
def act_events(role=Depends(auth({"admin", "family"}))): return repo.all("activity") + ccie.timeline[-100:]

def _act(iid, action, who, note, confirmed):
    if iid not in ccie.incidents: raise HTTPException(404, "Unknown incident")
    with engine_lock:
        result=ccie.act(iid, action, who, note, confirmed); persist_engine()
        return result
@app.post("/api/incidents/{iid}/acknowledge")
async def ack(iid: str, note: str = "", role=Depends(auth({"admin", "family"}))):
    i = _act(iid, "acknowledge", role, note, False); security_store.audit(role, "incident_acknowledged", iid, note); await publish([iid]); return i
@app.post("/api/incidents/{iid}/resolve")
async def resolve(iid: str, note: str = "", confirmed: bool = False, role=Depends(auth({"admin", "family"}))):
    i = _act(iid, "resolve", role, note, confirmed); security_store.audit(role, "incident_resolved", iid, f"confirmed={confirmed}; {note}"); await publish([iid]); return i


@app.post("/api/monitor/camera/start")
def start_camera(payload: dict, role=Depends(auth({"admin"}))):
    camera_id=str(payload.get("camera_id","")).strip()
    zone=str(payload.get("zone","")).strip()
    source=payload.get("source",0)
    if not camera_id or not zone: raise HTTPException(422,"camera_id and zone are required")
    if isinstance(source,str):
        source=source.strip()
        if source.isdigit(): source=int(source)
        elif not source.lower().startswith(("rtsp://","rtsps://","http://","https://")):
            raise HTTPException(422,"Camera source must be a webcam index or RTSP/HTTP(S) URL")
        elif "@" in source.split("://",1)[-1].split("/",1)[0]:
            raise HTTPException(422,"Do not embed camera credentials in the source URL; use a secured camera gateway")
    if not isinstance(source,int) and not isinstance(source,str): raise HTTPException(422,"Invalid camera source")
    interval=float(payload.get("sample_interval",0.5))
    if interval<0.05 or interval>10: raise HTTPException(422,"sample_interval must be between 0.05 and 10 seconds")
    return camera_manager.start(camera_id,source,zone,process_camera_frame,interval)

@app.post("/api/monitor/camera/{camera_id}/{action}")
def control_camera(camera_id: str, action: str, role=Depends(auth({"admin"}))):
    if action not in ("pause","resume","stop"): raise HTTPException(422,"action must be pause, resume or stop")
    result=camera_manager.control(camera_id,action)
    if result is None: raise HTTPException(404,"Unknown camera session")
    return result

@app.get("/api/monitor/status")
def monitor_status(role=Depends(auth({"admin","family"}))):
    return {"cameras":camera_manager.status(),"microphones":microphone_manager.status()}

@app.get("/api/monitor/cameras/{camera_id}/preview")
def camera_preview(camera_id: str, role=Depends(auth({"admin","family"}))):
    from fastapi.responses import Response
    item=preview_frames.get(camera_id)
    if not item: raise HTTPException(404,"No preview frame available yet")
    ts,content=item
    return Response(content=content,media_type="image/jpeg",headers={"Cache-Control":"no-store","X-Frame-Timestamp":str(ts)})

@app.get("/api/devices/cameras")
def camera_devices(role=Depends(auth({"admin"}))):
    devices=[]
    for index in range(6):
        cap=cv2.VideoCapture(index)
        available=bool(cap.isOpened())
        if available: cap.release()
        devices.append({"index":index,"available":available})
    return {"devices":devices,"note":"Enumeration probes indices 0–5 on the backend host"}

@app.post("/api/monitor/microphone/start")
def start_microphone(payload: dict, role=Depends(auth({"admin"}))):
    zone=str(payload.get("zone","")).strip()
    if not zone: raise HTTPException(422,"zone is required")
    device=payload.get("device",None)
    chunk=float(payload.get("chunk_seconds",3))
    if chunk<1 or chunk>10: raise HTTPException(422,"chunk_seconds must be between 1 and 10")
    try: return microphone_manager.start(zone,device,process_microphone_chunk,chunk)
    except Exception as e: raise HTTPException(503,f"Microphone unavailable: {e}")

@app.post("/api/monitor/microphone/{zone}/stop")
def stop_microphone(zone: str, role=Depends(auth({"admin"}))):
    result=microphone_manager.stop(zone)
    if result is None: raise HTTPException(404,"No microphone session for this zone")
    return result

@app.get("/api/devices/audio")
def audio_devices(role=Depends(auth({"admin"}))):
    try:
        import sounddevice as sd
        return {"devices":sd.query_devices()}
    except Exception as e:
        return {"devices":[],"status":"unavailable","error":str(e)}

@app.get("/api/events/recent")
def recent_events(limit: int = 100, role=Depends(auth({"admin","family"}))):
    limit=max(1,min(limit,300))
    return {"events":repo.all("event",limit),"incidents":repo.all("incident",limit)}

@app.post("/api/ws-ticket")
def create_ws_ticket(role=Depends(auth({"admin","family"}))):
    ticket=secrets.token_urlsafe(32)
    with ws_ticket_lock:
        now=time.time()
        for key,expiry in list(ws_tickets.items()):
            if expiry < now: ws_tickets.pop(key,None)
        ws_tickets[ticket]=now+60
    return {"ticket":ticket,"expires_in":60}

@app.websocket("/ws/events")
async def ws(sock: WebSocket, ticket: str = ""):
    with ws_ticket_lock:
        expiry=ws_tickets.pop(ticket,None)
    if not expiry or expiry < time.time(): await sock.close(code=4401); return
    await sock.accept(); sockets.append(sock)
    try:
        while True: await sock.receive_text()
    except WebSocketDisconnect:
        if sock in sockets: sockets.remove(sock)
