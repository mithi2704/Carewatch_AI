# CAREWATCH AI — Phase 3 Integration Report

## Phase 3 objective

Strengthen the Care Context Intelligence Engine (CCIE), make activity monitoring less brittle, connect coverage/evaluation information to the backend and existing AI Configuration UI, and provide reproducible offline evaluation tools. Phase 3 does not claim newly trained models or validated AI accuracy.

## Implemented

1. **Fresh-observation safety guard:** CCIE pauses care-gap timing when verified camera observations become stale. The stale interval is excluded from the accumulated absence duration when fresh observations return. Camera loss resets presence state to unknown; a later verified caregiver observation clears the active gap pointer while preserving the incident for human review. This prevents a long sensor outage from being counted as a continuous caregiver absence.
2. **Zone coverage health:** `GET /api/ccie/coverage` exposes coverage state, observation freshness/age and device availability. `GET /api/ai/status` includes coverage and active intelligence thresholds. `GET /api/ai/evaluation` returns detection, audio and tracking reports or explicit `Not evaluated` statuses.
3. **Activity analysis:** person bounding-box regions are used for motion estimates when available; broad frame-wide brightness changes are reduced; motion is smoothed and requires configurable consecutive movement samples. Camera obstruction, warm-up, person-not-visible, movement, stillness and prolonged no-movement are distinct states.
4. **Anonymous track namespacing:** ByteTrack IDs include camera namespace to avoid same-zone collisions between camera-local IDs. IDs remain transient and are not identities.
5. **Detection evaluation:** corrected one-to-one IoU matching and precision, recall, F1, false-positive/false-negative counts and optional mean latency.
6. **Audio evaluation:** human-labelled clip report with accuracy, macro precision/recall/F1, per-class metrics, confusion matrix and optional latency.
7. **Tracking evaluation:** limited ID-switch and gap/fragmentation diagnostic from manual track labels. It explicitly does not claim IDF1, HOTA or a full MOT benchmark.
8. **Frontend integration:** AI Configuration now displays model runtime status separately from measured evaluation, shows per-zone coverage freshness and polls AI status while connected.
9. **Configuration and documentation:** added `OBSERVATION_TIMEOUT_SECONDS`, `ACTIVITY_MOTION_THRESHOLD` and `ACTIVITY_MOVEMENT_CONFIRM_FRAMES`, evaluation CSV templates and instructions.

## Validation performed

- Python compile check: passed.
- Backend automated tests: **41 passed**.
- Frontend JavaScript syntax check: passed.
- Evaluation CLI usage checks: passed.
- Sample CSV evaluation smoke checks: passed; sample/template results are not product performance evidence.

FastAPI startup/shutdown now use a lifespan handler; the test suite completes without the earlier `on_event` deprecation warnings.

## Important limitations

- No real webcam, RTSP feed or microphone was connected for this phase's validation.
- YOLO, ByteTrack and YAMNet have not been measured against a representative CAREWATCH-labelled dataset. Do not quote model accuracy until the supplied offline tools are run on independently labelled local samples.
- Activity remains motion/inactivity analysis, not action recognition, fall detection or medical assessment. Thresholds require per-camera calibration.
- Tracking evaluation is a limited diagnostic, not a standard MOT benchmark. Track IDs may change and require human role re-verification.
- The model weights are not trained or fine-tuned by this phase. The evaluation tools do not train models.
- Provider delivery, full production identity/session security, TLS/deployment hardening, multilingual review and safety validation remain separate work.
- Audio categories are potential sound-event indicators only, not diagnoses or proof of distress. No facial recognition is used.

## Recommended next step

Collect a consented, privacy-reviewed sample from intended camera/microphone placements; independently annotate person boxes, audio event labels and track continuity; run the three evaluation tools; review false positives/negatives with caregivers and safety stakeholders; calibrate per-zone thresholds before any supervised pilot. Never deploy as an unattended emergency or medical decision system.
