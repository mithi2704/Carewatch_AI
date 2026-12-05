# CAREWATCH AI — full project (frontend + AI backend)

    carewatch-ai/
      frontend/index.html   standalone app (3 roles, CCIE demo simulator, AI Live connection panel)
      backend/              FastAPI + YOLO/ByteTrack + YAMNet + CCIE rule engine + tests

## 1. Frontend only (works immediately, Demo Mode)
In VS Code: install the "Live Server" extension, right-click `frontend/index.html` > Open with Live Server.
Or double-click index.html. Or: `cd frontend && python -m http.server 5500` then open http://localhost:5500

## 2. AI backend (VS Code terminal, Python 3.10-3.12 recommended)
    cd backend
    python -m venv .venv
    .venv\Scripts\activate          (Windows)      source .venv/bin/activate   (macOS/Linux)
    pip install -r requirements.txt   (large: TensorFlow + PyTorch via ultralytics)
    uvicorn app.main:app --reload     -> http://localhost:8000/docs
    pytest -q                         -> automated backend test suite

Copy `backend/.env.example` to `backend/.env`, set `BOOTSTRAP_ADMIN_EMAIL` and a unique `BOOTSTRAP_ADMIN_PASSWORD` (at least 12 characters), and configure `CORS_ORIGINS` for the frontend origin (Live Server commonly uses port 5500). Do not commit or share `.env`. Quick tests without TensorFlow/YOLO installed: the CCIE and event APIs work; camera/audio inference endpoints return an unavailable-model response until their dependencies and weights load.

## 3. Connect them
Open the frontend using the configured local origin, enter `http://localhost:8000` in Administrator > AI configuration > AI Live Mode, then sign in with the bootstrap administrator email/password. The visible role sign-in remains a Demo Mode workspace selector; backend account authentication is separate. Legacy API keys are only for controlled local/device integrations.

## Honest status
- Implemented foundations: CCIE rule engine, YOLO/ByteTrack and YAMNet integration paths, continuous camera/microphone capture, SQLite persistence, WebSocket events, generic webhook adapter, activity monitoring and offline evaluation utilities.
- Not validated: physical-device operation, model accuracy on representative labelled CAREWATCH data, activity thresholds in real rooms, provider notification delivery and independent production security. Evaluation status remains "Not evaluated" until human-labelled reports are generated locally.
- Phase 4 adds account/session foundations and a Docker/Caddy TLS deployment scaffold. Phase 5 adds optional TOTP MFA with encrypted authenticator secrets. Password recovery, household-level data isolation, penetration testing, general database encryption-at-rest and Postgres are not included.
- YAMNet outputs are uncalibrated indicators, not diagnoses. No facial recognition anywhere.
- Details and dataset notes: backend/README section below.



## Phase 1 update — continuous monitoring foundations

New backend services:
- `app/services/camera_monitor.py`: background camera capture sessions with webcam index or RTSP/HTTP source, pause/resume/stop, reconnect attempts, frame sampling and health metadata.
- `app/services/microphone_monitor.py`: optional `sounddevice` input stream, chunked mono audio capture and metadata-only processing.
- `POST /api/monitor/camera/start` with `{ "camera_id":"cam-1", "source":0, "zone":"z1", "sample_interval":0.5 }`
- `POST /api/monitor/camera/{camera_id}/{pause|resume|stop}`
- `POST /api/monitor/microphone/start` with `{ "zone":"z1", "device":null, "chunk_seconds":3 }`
- `POST /api/monitor/microphone/{zone}/stop`
- `GET /api/monitor/status`
- `GET /api/devices/audio`

The AI configuration page now includes camera and microphone controls and refreshed visual styling. The camera manager uses the backend host's camera access; a browser-hosted frontend cannot directly access a remote server's local webcam. RTSP sources must be authorised and reachable from the backend host.

## Important limitations
- Continuous microphone capture requires `sounddevice` plus a working OS audio input device. It is optional and may require platform audio libraries.
- YOLO weights and TensorFlow/YAMNet dependencies must be installed and loaded on the backend host. No model accuracy is claimed.
- Camera entry/exit events are anonymous tracking-view events, not identity recognition. ByteTrack IDs can change.
- Camera processing and microphone processing have automated mocked tests; real hardware and real-world model performance have not been validated.
- The current authentication remains the existing role-bound API-key mechanism; it is not production-grade account authentication.
- The frontend monitoring controls require the backend to be reachable from the browser and a valid administrator API key.


## Phase 2 completion foundations (this update)

- **Live event transport:** `/ws/events` now uses short-lived, one-use tickets issued by `POST /api/ws-ticket`; the browser UI subscribes after backend connection and reconnects after disconnects. `GET /api/events/recent` exposes recent persisted event metadata.
- **Persistent CCIE:** zone state, incidents, timeline, expected-visitor windows, verified roles and role assignments are restored from SQLite on API startup. SQLite uses WAL and a busy timeout.
- **Camera preview:** the backend retains only the latest annotated JPEG in memory per camera and serves it from `/api/monitor/cameras/{camera_id}/preview`. Frames are not written to disk by this feature. Camera device probing is available at `/api/devices/cameras` (indices 0–5 on the backend host).
- **Notification adapter:** set `NOTIFICATION_WEBHOOK_URL` to an HTTPS webhook endpoint to send medium/high incident updates. Delivery is asynchronous with three attempts; failures are recorded in `notification_delivery`. This is a generic webhook adapter, not a configured SMS/email/push provider.
- **Security improvements:** CORS defaults to localhost origins; camera source schemes are validated and URL-embedded credentials are rejected; WebSocket access uses short-lived tickets rather than long-lived API keys in the URL.

### Phase 2 environment configuration

Set these in the backend environment (do not commit real secrets):
- `CAREWATCH_API_KEYS=...` — unique high-entropy keys mapped to roles for this prototype.
- `CORS_ORIGINS=http://localhost:8000,http://127.0.0.1:8000` — comma-separated trusted browser origins.
- `NOTIFICATION_WEBHOOK_URL=https://your-approved-webhook-endpoint` — optional incident webhook.
- `DB_PATH=carewatch.db` — persistent SQLite database path.

### Still requiring external validation / provider setup

Real webcam/RTSP/microphone soak tests, model accuracy/false-positive evaluation, deployment-grade identity/session management, TLS termination, provider-specific SMS/email/push credentials and delivery receipts, and multilingual translation review are not completed by code changes alone. The browser's preview refresh is metadata/UI support; it is not a low-latency video streaming protocol. No claim of validated fall detection, diagnosis, or model accuracy is made.


### Offline detection evaluation utility

`backend/app/evaluation/evaluate_detection_csv.py` compares manually labelled person boxes with model predictions using IoU matching and reports precision, recall, F1, FP/FN and optional mean prediction latency. Prepare two CSVs with columns `frame_id,x1,y1,x2,y2`; prediction CSV may also include `latency_ms`. Run from `backend/app/evaluation`:
`python evaluate_detection_csv.py ground_truth.csv predictions.csv 0.5`
The tool does not include a dataset or produce accuracy claims until real labelled predictions are supplied.


### Remaining product work — not represented as complete

- Account/session authentication and MFA are available for backend accounts. Password reset, verified-email invitations and caregiver/family invitation acceptance remain pending. Legacy role API keys remain only as a controlled local/device compatibility path; keep keys on the backend only.
- The webhook adapter is generic. Configure and test an approved provider to achieve email/SMS/push delivery, escalation policy, receipts and operational support.
- Tamil/Hindi localisation, accessibility review and end-to-end browser/device testing remain pending.
- The camera preview endpoint serves the most recent annotated JPEG, not continuous video playback. Use a proper authenticated streaming service for a production low-latency feed.
- AI model quality is unmeasured until labelled local recordings and predictions are evaluated. The evaluation utility is a measurement tool, not evidence of accuracy.

## Phase 3 — Care Context Intelligence and evaluation integration

This phase strengthens the intelligence and measurement layer. It does **not** train a new model or claim measured model accuracy without labelled local data.

### Intelligence changes

- **Fresh-observation guard:** CCIE now pauses care-gap creation when the last verified camera observation is older than `OBSERVATION_TIMEOUT_SECONDS`. A stopped/stale stream is represented as unknown sensor coverage, not as evidence of caregiver absence.
- **Coverage health API:** `GET /api/ccie/coverage` (admin/family) reports per-zone coverage state, observation freshness/age, and camera/microphone availability. `/api/ai/status` also includes coverage and active intelligence thresholds.
- **Activity pipeline:** motion analysis uses a smoothed person-region ROI when bounding boxes are available, subtracts broad frame-wide illumination changes, and applies a short movement-confirmation hysteresis. It distinguishes camera obstruction, warm-up/insufficient data, person-not-visible, movement, stillness, and prolonged no-movement. It remains a coarse motion cue, not action recognition, fall detection, or a medical assessment.

### Offline evaluation tools

Run from `backend` after preparing human-labelled CSVs:

```bash
python -m app.evaluation.evaluate_detection_csv ground_truth.csv predictions.csv 0.5 --output app/eval/results.json
python -m app.evaluation.evaluate_audio_csv audio_labelled_predictions.csv --output app/eval/audio_results.json
python -m app.evaluation.evaluate_tracking_csv tracking_labelled.csv --output app/eval/tracking_results.json
```

- Detection reports one-to-one IoU precision/recall/F1, FP/FN and mean supplied prediction latency.
- Audio reports accuracy, macro precision/recall/F1, per-class results and confusion matrix from human-labelled clips.
- Tracking reports a limited diagnostic count of anonymous track ID switches and fragmentations. It is **not** a full IDF1/HOTA/MOT benchmark.
- CSV templates are under `backend/app/evaluation/templates/`. Replace the example rows with your own labelled observations; do not report template/example metrics as product performance.
- `GET /api/ai/evaluation` (admin) returns detection, audio and tracking reports when present; otherwise each remains `Not evaluated`. The AI Configuration panel continues to show detection report status through `/api/ai/status`.

### New environment controls

- `OBSERVATION_TIMEOUT_SECONDS=600` — maximum age of verified camera observations for care-gap evaluation.
- `ACTIVITY_MOTION_THRESHOLD=1.5` — smoothed ROI/frame motion threshold; tune per camera and sampling rate.
- `ACTIVITY_MOVEMENT_CONFIRM_FRAMES=2` — consecutive movement samples required to reset inactivity.

### Phase 3 validation boundaries

Automated tests exercise stale-sensor protection, activity state transitions and the offline evaluation math. They do not validate YOLO/YAMNet accuracy, tracking quality, or activity semantics on actual care environments. Real camera/microphone soak tests, representative labelled datasets, threshold calibration by zone, and independent safety review are still required. Sound labels remain potential indicators only. No facial recognition is used.

### Phase 3 tracking identity scope

Anonymous ByteTrack IDs are now namespaced by camera (for example, `cam-1:T3`) so two cameras in one zone cannot accidentally share the same transient ID assignment. IDs are still temporary tracker labels, not identities; they may change after occlusion, reconnects, tracker resets or camera changes. Administrators must re-verify role assignments when a new track appears.


## Phase 4 — account security, privacy controls and deployment scaffold

### Account and session authentication

The backend now supports SQLite-backed user accounts and revocable bearer sessions:
- `POST /api/auth/login` — `{ "email": "...", "password": "..." }`; returns a random session token (8-hour default).
- `GET /api/auth/me` — current account and role.
- `POST /api/auth/logout` — revokes the current session.
- `POST /api/auth/change-password` — requires `current_password` and `new_password` (minimum 12 characters); revokes all active sessions for that account.
- `GET /api/admin/users` and `POST /api/admin/users` — administrator-only account management.
- `POST /api/admin/users/{user_id}/disable|enable` — disable accounts; disabling revokes sessions.
- Roles: `admin`, `family`, `caregiver`. The `service` role remains intended for controlled device/API integrations, not human login.

Passwords are stored as salted PBKDF2-HMAC-SHA256 hashes. Session token digests, not raw tokens, are stored in SQLite. Login attempts are rate-limited per source IP. A first administrator can be bootstrapped by setting `BOOTSTRAP_ADMIN_EMAIL` and a unique `BOOTSTRAP_ADMIN_PASSWORD` (12+ characters) before first startup; bootstrap only occurs when the user table is empty. Do not leave bootstrap credentials in environment files after provisioning.

Legacy role API keys remain available for local development and device integrations. Set `ALLOW_LEGACY_API_KEYS=false` in production. Never put API keys or passwords in frontend source code.

### Privacy and accountability controls

- `POST /api/privacy/consent` records a consent decision with subject, purpose, granted/withdrawn status, recorder and note.
- `GET /api/privacy/consent` retrieves consent records for authorised administrators/family users.
- `GET /api/admin/security/audit` returns security/account audit entries.
- `POST /api/admin/privacy/retention` with `{ "telemetry_days": 90 }` deletes older detection, audio-metadata, activity, tracking and event telemetry records (allowed range 7–3650 days). Incident history, consent records and security audit records are retained.
- Raw audio/video is not stored by the monitoring pipelines; the latest annotated camera preview remains memory-only. Confirm consent and retention requirements with all affected people before enabling monitoring.

### Signed notification webhook

When `NOTIFICATION_WEBHOOK_URL` is configured, outgoing incident JSON includes `X-Carewatch-Event`. If `NOTIFICATION_WEBHOOK_SECRET` is configured, `X-Carewatch-Signature` contains an HMAC-SHA256 signature (`sha256=<hex>`). Verify this signature at the receiving endpoint. Production delivery requires HTTPS. This remains a generic webhook adapter; it is not a built-in SMS, email or push provider and delivery receipts/escalation depend on the receiving service.

### Production deployment scaffold (Docker + Caddy)

1. Copy `.env.production.example` to `.env.production`.
2. Set a real domain in `CAREWATCH_DOMAIN` (DNS A/AAAA records must point to the host), `BOOTSTRAP_ADMIN_EMAIL`, a unique random `BOOTSTRAP_ADMIN_PASSWORD`, `NOTIFICATION_WEBHOOK_SECRET`, `CORS_ORIGINS=https://<your-domain>` and `TRUSTED_HOSTS=<your-domain>`.
3. Ensure `DB_PATH=/data/carewatch.db`, `ENVIRONMENT=production`, and `ALLOW_LEGACY_API_KEYS=false`.
4. Export the domain for Compose interpolation: `export CAREWATCH_DOMAIN=carewatch.example.com` (PowerShell: `$env:CAREWATCH_DOMAIN="carewatch.example.com"`).
5. Run `docker compose up -d --build`. Caddy serves the existing static frontend and reverse-proxies `/api/*` and `/ws/*` over automatic HTTPS. The API container is not published directly to the public host.
6. Sign in through the frontend with the bootstrap administrator email/password, then create individual family/caregiver accounts in the backend using the administrator API.

The container uses one Uvicorn worker because camera sessions and some runtime state are process-local. Use a durable mounted volume and scheduled encrypted off-host backups. Run `python deployment/backup_db.py /secure/backup/path/carewatch.db` from the host/container environment. Restore drills are required before pilot use.

### Production configuration example

See `.env.production.example`. Do not commit `.env.production`, database files, model weights, labelled recordings or backups. Use encrypted disks/volumes and restrict OS access. Configure host firewall, DNS, TLS, patching, monitoring and backup retention independently.

### Phase 4 validation boundary / remaining work

Automated tests cover account provisioning, password policy, session login/logout, role restrictions, consent/audit records and security headers. They do not constitute a penetration test or legal/privacy compliance certification. Before a real household pilot, still complete:
- Passkeys, password reset and verified email workflows. TOTP MFA is added in Phase 5.
- Household/tenant-level data isolation and invitation acceptance flows.
- Independent penetration testing, dependency/container scanning, key rotation and encrypted-at-rest storage.
- Provider-specific notification integration and delivery-receipt tests.
- Accessibility and professional Tamil/Hindi translation review.
- Real-device soak testing, model evaluation on representative labelled recordings and an incident-response drill.
- Legal review of consent, retention, employment and child/elder safeguarding requirements in the operating jurisdiction.

CAREWATCH AI is a decision-support and review tool. It does not identify people by face, diagnose medical conditions, prove abuse, or guarantee prevention of harm.

## Phase 5 — authenticator MFA and deployment preflight

- Account owners can enroll TOTP authenticator MFA from Administrator > AI Live Mode after signing in. The backend exposes `GET /api/auth/mfa/status`, `POST /api/auth/mfa/setup`, `POST /api/auth/mfa/confirm` and `POST /api/auth/mfa/disable`.
- Login for an MFA-enabled account requires a current six-digit authenticator code or one unused recovery code. Eight single-use recovery codes are returned once after enrollment; store them offline.
- TOTP secrets are encrypted in SQLite using Fernet. Set a unique `MFA_ENCRYPTION_KEY` in the environment before enrolling MFA. Generate one with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Back up this key separately in a secret manager. Losing it prevents decrypting enrolled MFA secrets; rotating it requires a planned re-enrollment/migration.
- Run the production configuration check from the project root: `python deployment/preflight.py`. It checks required production environment values and HTTPS/CORS settings. It does not perform a penetration test, provider connectivity check or legal compliance assessment.
- Frontend controls now include MFA enrollment/confirmation and visible keyboard-focus/reduced-motion support.

### Phase 5 boundaries

MFA is optional per account until each user enrolls it; an administrator must enforce an organization-wide policy operationally. Phase 6 adds password reset, verified-email workflows, one-household-per-deployment isolation, SMTP/Twilio adapters and core Tamil/Hindi navigation. Passkeys, shared multi-tenant SaaS isolation, professional full-app translation and independent security testing remain outside this release. Do not describe this build as production-certified.

## Phase 6 — operational completion pack (this update)

### Account recovery and verified email
- Added one-time email-verification and password-reset token flows. Tokens are stored as SHA-256 digests, expire (24 hours for verification; 30 minutes for reset), are single-use and password reset revokes active sessions.
- SMTP delivery is configured with `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_STARTTLS` and `SMTP_USE_SSL`. Set `REQUIRE_VERIFIED_EMAIL=true` for production. The initial bootstrap administrator is marked verified; newly created accounts must verify their email when enforcement is enabled.
- Recovery endpoints: `POST /api/auth/request-verification`, `POST /api/auth/verify-email`, `POST /api/auth/request-password-reset`, `POST /api/auth/reset-password`. Responses are generic for unknown email addresses. Requests are rate-limited.
- Local development without SMTP returns a `development_token` so the workflow can be exercised. This fallback is disabled in production.

### Household isolation boundary
- This build enforces **one household per deployment and database**. Set a unique `HOUSEHOLD_ID` for every production household. Startup writes the identifier into the database and refuses to reuse a database under a different household ID.
- Every household must have its own backend deployment, SQLite database volume, encryption keys, notification recipients and backup location. This is a hard deployment isolation boundary, not a shared multi-tenant SaaS implementation. Do not host multiple households in one instance. A future multi-tenant SaaS requires tenant-scoped records, CCIE state, query filters and authorization tests throughout the data plane.

### Notification providers
- Existing signed webhook remains supported.
- SMTP incident email: `NOTIFICATION_EMAIL_TO` (comma-separated) plus SMTP settings.
- Twilio SMS: `NOTIFICATION_SMS_TO`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM`.
- Delivery records distinguish provider acceptance from a human reading an alert; SMTP/Twilio acceptance is not proof of inbox delivery or user acknowledgement. Configure opt-in recipients, verify sender registration/provider rules, and test real delivery in your provider account. No provider is active unless configured.

### Operational scripts
- `deployment/hardware_diagnostics.py --seconds 60 --audio-seconds 3` probes local cameras, optional `CAREWATCH_RTSP_URL`, and microphone capture. It discards raw media and emits metadata only.
- `deployment/verify_backup.py <backup.db>` checks SQLite integrity and table counts.
- `DB_PATH=/path/to/carewatch.db python deployment/restore_db.py <backup.db>` restores after stopping the service and creates a `.pre-restore` copy.
- `deployment/security_scan.py` runs Bandit and pip-audit if installed. Install them with `pip install bandit pip-audit`. This is not an independent penetration test.
- `REAL_WORLD_VALIDATION_GUIDE.md` documents VS Code setup, device acceptance, labelled model evaluation, the care-gap pilot scenario, notification configuration, backup/restore and external security testing.
- VS Code tasks are in `.vscode/tasks.json`; launch helpers are `start_backend_windows.bat` and `start_backend_mac_linux.sh`.
- Core navigation labels have English/Tamil/Hindi language selection. These translations are a core navigation layer, not a professionally reviewed full translation of every dynamic sentence.

### Phase 6 validation boundaries
Automated tests cover one-time account tokens, password reset/session revocation, single-household database marker enforcement and an end-to-end CCIE gap/escalation/camera-loss scenario. Real camera/RTSP/microphone operation, labelled YOLO/ByteTrack/YAMNet performance, actual SMTP/Twilio/webhook delivery, backup restore on production data, and independent penetration testing must be executed in the target environment. The build is not security-certified or production-certified.


### Phase 6 build verification

- Backend tests: **60 passed** in the build environment, including family/caregiver account login and role-permission checks.
- Python compilation, frontend JavaScript syntax, locale/task JSON and Docker Compose YAML validation: passed.
- SQLite backup/verify/restore smoke round-trip: passed using a temporary test database.
- Physical webcam/microphone probe: no devices were exposed to the build environment. Run the hardware diagnostic on the target PC.
- No labelled CAREWATCH recordings, provider credentials or independent penetration-test engagement were supplied; model accuracy, real notification delivery and external security certification are therefore **not verified**.
