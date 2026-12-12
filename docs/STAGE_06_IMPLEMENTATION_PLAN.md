# STAGE 06 — IMPLEMENTATION PLAN

1. **Voice Services (`src/voice/`):**
   - `vad.py` (`VoiceActivityService`): Silero VAD v5 (`[1, 576]` 64-sample context + 512-sample chunk + partial-chunk zero-padding + state carry-over) via `_stage03_remediation\python_env` worker or `onnxruntime`.
   - `stt.py` (`SpeechRecognitionService`): Modular EN (`faster-whisper tiny int8` / `whisper-cli.exe` fallback) + HI (`vosk-model-small-hi-0.22`) + explicit Hinglish degradation/uncertainty reporting, temporary audio buffers released immediately.
   - `speaker.py` (`SpeakerIdentificationService`): WeSpeaker ResNet34-LM (`voxceleb_resnet34_LM.onnx`) embedding + calibrated similarity threshold, explicit enrollment consent, unknown speaker handling, never authentication.
   - `tts.py` (`SpeechSynthesisService`): Piper EN primary + Windows SAPI5 fallback, interruptible playback state, explicit unsupported-language reporting for local Hindi neural TTS.
   - `turn_manager.py` (`VoiceService` / conversation turn manager): Listening -> VAD -> STT -> `CentralBrain` -> TTS with barge-in interruption and latency measurement.
2. **Vision Services (`src/vision/`):**
   - `camera.py` (`CameraService`): OFF by default, discovery, selection, start/stop, FPS/resolution controls, immediate shutdown, error recovery.
   - `biometric_vault.py`: DPAPI-protected DEK + AES-256-GCM encrypted SQLite biometric templates (`PRAGMA secure_delete = ON`, `wal_checkpoint(TRUNCATE)`), explicit consent & revocation.
   - `pipeline.py` (`FaceDetectionService`, `FaceTrackingService`, `FaceRecognitionService`, `ExpressionCueService`): YuNet detection, IoU/centroid temporary multi-person tracking IDs (separate from permanent user IDs), SFace consent-based recognition, and YuNet-crop (`>= 256px`) -> MediaPipe cautious expression cues (never claiming emotional certainty).
3. **Multimodal Central Brain Integration (`src/brain/multimodal.py`, `src/interface/api.py`):**
   - `MultimodalContextService`: Typed `MultimodalObservation` fusing text/speech/speaker/vision/cues with timestamps & confidences, enforcing context isolation (no auto-memory, no speaker-as-auth, no raw frames/biometrics to cloud, `CloudConsent` preserved).
   - Authenticated API endpoints (`/api/v1/voice/*`, `/api/v1/vision/*`, `/api/v1/multimodal/observe`) enforcing ownership, `ResourceGuard`, and no raw biometric template exposure.
4. **Testing, Benchmarking & Public Review Repo:**
   - Unit + real-fixture/real-process Voice, Vision, Multimodal, and full Stage 04+05+06 regression tests (`_stage03b` + `_stage03d` + `_stage03_remediation` isolated workers), real latency/RSS benchmarks, security scan, and new public GitHub review repo.
