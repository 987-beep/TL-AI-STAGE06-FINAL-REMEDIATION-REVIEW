# STAGE 06 — RISK REGISTER

| Risk ID | Risk | Severity | Mitigation |
|---|---|---|---|
| `R-06-01` | Python venv dependency split (`fastapi` in `_stage03b`, `cv2`/`mediapipe` in `_stage03d`, `onnxruntime`/`vosk`/`faster-whisper` in `_stage03_remediation`) | **HIGH** | Invoke Voice & Vision heavy runtimes via isolated worker subprocesses targeting their exact verified Python envs; keeps UI/API responsive and crash-isolated. |
| `R-06-02` | 15.88 GiB host RAM exhaustion if Voice + Vision + 1.5B LLM load simultaneously | **HIGH** | Enforce `ResourceGuard` (`>= 3.00 GiB` reserve), sequential LLM/heavy swapping, and bounded queues; never load all models at once. |
| `R-06-03` | Hinglish STT & local Hindi neural TTS unsupported locally | **MEDIUM** | Report Hinglish degradation & Hindi TTS unavailability honestly; never fake local Hindi neural TTS. |
| `R-06-04` | SFace accuracy drop in low light & no 2D anti-spoofing | **HIGH** | Keep `SFace` strictly non-auth, enforce crop quality/low-light checks, mark unknown/uncertain conservatively, never auto-enroll. |
| `R-06-05` | Biometric/audio privacy leakage | **CRITICAL** | Camera OFF by default, temporary audio buffers released post-turn, DPAPI+AES-256-GCM vault, explicit consent & revocation, no raw biometrics in logs/APIs/cloud. |
