# TL AI SYSTEM — Stage 06 Test Report

**Log File:** `logs/stage06_remediation_tests.log`  
**Command:** `A:\KAATYA TL BROS\TL AI SYSTEM\_stage03b\python_env\Scripts\python.exe -m unittest discover -s tests -t . -v`

## 1. Summary

- **Total Tests Executed:** `63` (Stage 04 + Stage 05 + Stage 06)
- **Passed:** `63`
- **Failed:** `0`
- **Errors:** `0`
- **Skipped:** `0`
- **Duration:** `126.162s`
- **Exit Code:** `0` (`OK`)

## 2. Stage 06 Remediation Tests (`16` Integration Tests Across 3 Suites)

- `tests/integration/test_stage06_voice.py` (`5` tests): Silero VAD, EN/HI/Hinglish STT, WeSpeaker consent/match/revoke, Piper EN + unsupported Hindi TTS, VoiceService E2E turn + barge-in.
- `tests/integration/test_stage06_vision_and_multimodal.py` (`4` tests): Camera default OFF + invalid index `ERROR`, BiometricVault consent/encryption/revocation, multi-person YuNet/SFace/MediaPipe + low-light, Multimodal + authenticated API endpoints.
- `tests/integration/test_stage06_remediation_security.py` (`7` tests):
  1. `test_real_camera_persistent_worker_bounded_queue_and_restart` (real `Lenovo EasyCamera` index 0)
  2. `test_biometric_vault_key_rotation_tamper_and_cross_user_isolation` (DPAPI + AES-256-GCM rotation, tamper fail-closed, cross-user `403`/rejection)
  3. `test_speaker_profile_persists_across_restart_and_rejects_different_speaker` (restart persistence + independent trimmed + `michael`/`daniel`/`hi_alpha` negative tests)
  4. `test_real_audio_playback_and_mid_speech_barge_in` (real `Speakers (Realtek High Definition Audio)` live playback + active `waveOutReset` interruption)
  5. `test_microphone_permission_and_missing_hardware_reporting` (`PermissionError` without consent, `MicState.ERROR` when no mic device attached)
  6. `test_face_tracking_reacquisition_and_expiration` (IoU reacquisition within `max_missed_frames` and expiration after prolonged absence)
  7. `test_multimodal_context_reaches_brain_and_api_security` (context injected into `CentralBrain`, excluded from `MemoryStore`, Voice/Biometrics/Multimodal API security)

## 3. Regression Suite (`47` Stage 04 + Stage 05 Tests)

All `47` Stage 04 foundation, `ResourceGuard`, `ModelRegistry`, `MemoryStore`, `WorkerOrchestrator`, Stage 05 real `llama-server` E2E, persistence restart, and RBAC/invitation security tests passed (`0` regressions).
