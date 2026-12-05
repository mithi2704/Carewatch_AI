# CAREWATCH AI — Phase 6 pilot validation and operational checklist

This guide turns the remaining external checks into repeatable acceptance steps. Do not describe a check as passed until a named tester records the result, date, hardware, software/model versions and evidence.

## 1. Run locally in VS Code

Recommended: Python 3.10–3.12 (3.11 is used by the Docker image).

**Windows PowerShell**

```powershell
cd carewatch-ai\backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env; set BOOTSTRAP_ADMIN_EMAIL and a unique BOOTSTRAP_ADMIN_PASSWORD.
uvicorn app.main:app --reload
```

**macOS / Linux**

```bash
cd carewatch-ai/backend
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
# Edit .env; set BOOTSTRAP_ADMIN_EMAIL and a unique BOOTSTRAP_ADMIN_PASSWORD.
uvicorn app.main:app --reload
```

In a second terminal, serve the frontend from the project root:

```bash
python -m http.server 5500 --directory frontend
```

Open `http://localhost:5500`. The account login is separate from the visible Demo Mode role selector. API docs: `http://localhost:8000/docs`.

## 2. Physical camera / RTSP / microphone smoke and soak test

On the machine that physically owns the camera/microphone, activate the backend virtual environment and run:

```bash
python deployment/hardware_diagnostics.py --seconds 60 --audio-seconds 3
```

To test an authorised RTSP camera, set `CAREWATCH_RTSP_URL` in the environment before running. Do not put credentials in shared shell history or reports. The script samples webcam indices 0–5, the configured RTSP source, and available microphone inputs. It discards captured image/audio arrays and prints only device metadata, frame counts/FPS and audio RMS. Repeat for at least 2 hours during the pilot; this script itself is a bounded smoke test, not the 2-hour soak run.

Acceptance: correct camera source, stable frame acquisition, no repeated reconnect loop, no device lock conflicts, audio capture succeeds at expected sample rate, backend status reflects device loss, and recovery restores coverage without treating stale data as absence. Record operating system, camera model, microphone model, resolution, lighting, noise, sample interval, frame loss and reconnect time.

## 3. Labelled model evaluation

Use only recordings collected with informed consent and appropriate permissions. Store data locally with restricted access; never upload household recordings into source control. Keep a separate train/tune set and held-out evaluation set. Label every sampled frame/clip before reviewing predictions to reduce confirmation bias.

- Detection CSV templates: `backend/app/evaluation/templates/detection_ground_truth.csv` and `detection_predictions.csv`. Run `python backend/app/evaluation/evaluate_detection_csv.py GT.csv PRED.csv 0.5 --output backend/app/eval/results.json`.
- Audio template: `backend/app/evaluation/templates/audio_labelled_predictions.csv`. Run `python backend/app/evaluation/evaluate_audio_csv.py LABELS.csv --output backend/app/eval/audio_results.json`.
- Tracking template: `backend/app/evaluation/templates/tracking_labelled.csv`. Run `python backend/app/evaluation/evaluate_tracking_csv.py TRACKS.csv --output backend/app/eval/tracking_results.json`.

Record class definitions, sampling, annotator agreement, IoU threshold, confidence threshold, hardware, model weights hash/version, CPU/GPU, latency percentiles and false positives per hour. Report results only for the exact labelled sample and protocol. The included tracking tool reports ID switches and fragmentation; it is not a full MOTChallenge metric. YAMNet labels remain potential sound indicators, not diagnosis or proof of distress.

## 4. Care-gap end-to-end acceptance scenario

Use a consented test room and a volunteer acting as caregiver/dependent; do not stage a real vulnerable-person risk.

1. Verify both roles manually in the correct zone; confirm normal coverage.
2. Have the caregiver leave the monitored zone while the volunteer dependent remains in view.
3. Confirm no care-gap incident before the configured threshold.
4. Confirm one incident appears after the threshold, with explainable evidence and timestamps.
5. Disconnect the camera before the threshold in a separate run; coverage must become unavailable/unknown and must not generate a false absence alert.
6. Restore camera; verify fresh observations resume and no duplicate incident is created.
7. Trigger a safe, consented sound test; confirm the audio label is presented as a potential indicator and priority correlation is explainable.
8. Verify family notification delivery, acknowledge, resolve, and confirm history is retained.
9. Repeat with multiple zones, visitors, poor lighting, occlusion, network interruption and microphone loss.

A successful simulated test is not proof of safety performance. Set local thresholds only after calibration and human review.

## 5. Household data isolation model

This release deliberately uses **one household per deployment/database**, not a shared multi-tenant database. Set a unique `HOUSEHOLD_ID`, separate DB volume, backup location, secrets and deployment for every household. Startup records the household marker in SQLite and refuses to start if a different household ID tries to reuse that database. Do not put two households into one installation. A future shared SaaS deployment needs a full tenant-aware data model and tenant-scoped queries/CCIE state before it can safely host multiple households.

## 6. Email verification and password recovery

Configure SMTP in `backend/.env` (or production secret store): `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_STARTTLS=true`. Set `REQUIRE_VERIFIED_EMAIL=true` in production. New accounts receive a one-time verification token; users can request a new verification message. Password reset tokens expire after 30 minutes, are stored as hashes, are single-use, and revoke existing sessions. In development only, if SMTP is absent, API responses show a development token to support local testing. Never expose this development fallback in production.

## 7. Real notifications

- Email: set `NOTIFICATION_EMAIL_TO` and SMTP variables.
- SMS: set `NOTIFICATION_SMS_TO`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM`.
- Webhook: set `NOTIFICATION_WEBHOOK_URL` (HTTPS in production) and `NOTIFICATION_WEBHOOK_SECRET`.

Only configure recipients who have explicitly agreed to receive monitoring alerts. Verify provider account, sender registration, opt-in, regional rules, delivery status and failure handling. Do not treat an HTTP 2xx response as proof that a person read the alert. The adapter records attempted channel outcomes; escalation/on-call procedures still require an operational owner.

## 8. Backup and recovery drill

Stop the service or use the SQLite online backup utility while the DB is live:

```bash
python deployment/backup_db.py /secure/path/carewatch-backup.db
python deployment/verify_backup.py /secure/path/carewatch-backup.db
```

Restore only after stopping CAREWATCH:

```bash
DB_PATH=/path/to/carewatch.db python deployment/restore_db.py /secure/path/carewatch-backup.db
```

The restore tool creates `.pre-restore` before replacing an existing database. Store backups encrypted off-host, restrict access, rotate them, and test restore on a separate staging copy at least quarterly.

## 9. Security review

Run `pip install bandit pip-audit`, then `python deployment/security_scan.py`. Resolve and document all findings. Also run container image scanning, secrets scanning, TLS/config review, access-control testing and an independent penetration test by a qualified tester. The included scanner is static/dependency hygiene only; it is not a penetration test or certification.

## 10. Release acceptance record

For every test, record: test ID, date/time, tester, household deployment ID, device models, OS, app commit/archive SHA-256, model weights SHA-256, scenario, expected result, actual result, evidence path, severity, owner and retest status. Do not publish accuracy claims, safety claims or production-readiness claims until independent evidence supports them.
