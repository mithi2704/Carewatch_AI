# CAREWATCH AI — Phase 2 Integration Update

## Delivered in this project update

1. **Live event transport:** backend publishes incident, detection-batch, activity and audio-indicator messages to authenticated WebSocket clients. A short-lived one-use ticket is issued by `POST /api/ws-ticket`; the browser subscribes and reconnects automatically.
2. **Live dashboard behavior:** the existing standalone HTML frontend now listens for live backend events, displays a live event feed and refreshes monitoring status every five seconds while connected.
3. **Persistent CCIE state:** SQLite stores/restores CCIE zones, incidents, timeline, expected-visitor windows, role assignments and verified-role state. SQLite WAL and a busy timeout are enabled.
4. **Camera preview foundation:** latest annotated JPEG is held in memory and exposed via an authenticated endpoint. The preview is not stored on disk. Camera device probing checks backend-host indices 0–5.
5. **Notification adapter:** optional asynchronous webhook delivery for medium/high open incidents, with up to three attempts, deduplication per incident and delivery status records. Requires a separately configured HTTPS provider endpoint.
6. **Security improvements:** default CORS is restricted to localhost origins; camera source types are validated and embedded URL credentials are rejected; WebSocket uses short-lived tickets instead of long-lived API keys in query strings; local `.env` is excluded from the ZIP.
7. **Activity alert handling:** repeated still frames no longer create a new inactivity incident every sample; movement resets the inactivity alert cycle.
8. **Evaluation utility:** added a CSV-based IoU detection evaluation script reporting precision, recall, F1, false positives/negatives and optional prediction latency.

## Validation performed

- Python `compileall`: passed.
- Backend pytest: **31 passed**.
- Frontend JavaScript syntax check (`node --check`): passed.
- Evaluation utility CLI usage check: passed.

FastAPI currently emits four deprecation warnings because the project still uses `on_event` startup/shutdown handlers. They do not fail the tests and should be migrated to lifespan handlers in a later cleanup.

## Important limitations — do not claim these are complete

- No physical webcam, RTSP camera or microphone was connected for this validation. Hardware compatibility, reconnection behavior and long-running stability still need real-device testing.
- The camera preview is the latest annotated JPEG, not a continuous low-latency video stream.
- The webhook is generic. SMS, email or push delivery requires provider credentials, configuration, delivery receipts, escalation rules and end-to-end tests.
- Authentication remains prototype role-bound API keys. Production user accounts, secure browser sessions, password reset, MFA, revocation, invitation flows and audit-grade authorization are not implemented.
- YOLO/YAMNet accuracy has not been measured on a labelled CAREWATCH dataset. The evaluation utility is provided, but no precision/recall figures or safety guarantees are claimed.
- Activity monitoring remains basic motion/inactivity logic and is not validated fall detection or medical assessment.
- Complete Tamil/Hindi localisation, accessibility review, production TLS/deployment hardening and penetration testing remain pending.
- No facial recognition is used. Sound labels are potential model indicators, not diagnoses or proof of distress.

## Suggested run

1. Extract the ZIP.
2. `cd carewatch-ai/backend`
3. Create a virtual environment and install `pip install -r requirements.txt`.
4. Copy `.env.example` to `.env` and replace all example API keys with high-entropy values. Set trusted `CORS_ORIGINS`; configure `NOTIFICATION_WEBHOOK_URL` only if an approved HTTPS webhook is available.
5. Run `uvicorn app.main:app --host 127.0.0.1 --port 8000`.
6. Open `carewatch-ai/frontend/index.html`, sign into the Administrator demo workspace, connect to the backend URL and use AI Configuration.

The demo login is still a frontend demonstration. Do not expose the API keys in public frontend code or deploy this build as a production care/safety service.
