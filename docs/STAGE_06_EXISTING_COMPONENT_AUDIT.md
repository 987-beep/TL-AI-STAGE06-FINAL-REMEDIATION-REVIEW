# STAGE 06 — EXISTING COMPONENT AUDIT & COMPATIBILITY MATRIX

**Date:** 2026-12-12  
**Workspace:** `A:\KAATYA TL BROS\TL AI SYSTEM\TL_AI_PRODUCTION`

## 1. Compatibility Matrix (Stage 03–05 Verified Components)
| Component | Path / Runtime | Verified Status | Measured Latency / RSS | Known Limitations & Stage 06 Policy |
|---|---|---|---|---|
| **Silero VAD v5** | `_stage03e\models\silero_vad.onnx` (`_stage03_remediation` `onnxruntime 1.32.0`) | **PASS** | `0.35–0.42 ms/chunk` | Requires `[1, 576]` input (64-sample context + 512 16 kHz chunk) + state carry-over. |
| **Whisper.cpp (`tiny` / `base`)** | `_stage03b\bin\whisper_cpp\Release\whisper-cli.exe` | **PASS (EN)** | `2.072s` EN (`tiny`) | Poor on Hinglish; outputs Urdu script on Hindi `base`. Primary local EN CLI fallback. |
| **Faster-Whisper `tiny int8`** | `_stage03_remediation\models\models--Systran--faster-whisper-tiny` | **PASS (EN)** | `0.845s` EN | PyAV decode fails on Python 3.14 -> pass `numpy` float32 array directly. Hallucinates on Hinglish. |
| **Vosk Hindi (`0.22`)** | `_stage03_remediation\models\vosk-model-small-hi-0.22` | **PASS (HI)** | `1.551s` HI | Accurate Devanagari for pure Hindi; degrades on Hinglish code-switching. |
| **WeSpeaker ResNet34-LM** | `_stage03e\models\voxceleb_resnet34_LM.onnx` | **PASS (Embeddings)** | `~100–200 ms` | Speaker similarity only; NEVER treated as authentication or proof of identity. |
| **Piper EN (`lessac-medium`)** | `_stage03b\bin\piper\piper\piper.exe` + `en_US-lessac-medium.onnx` | **PASS (EN)** | `RTF 0.612` (`2.048s`) | Local EN primary TTS. `hi_IN-rohan-medium.onnx` crashed (`0xC0000409`) and remains excluded. |
| **Windows SAPI5** | Built-in `System.Speech` | **PASS (EN Fallback)** | `0.954s` | Built-in EN fallback; Hindi SAPI5 voice not guaranteed on Windows 10 Home. |
| **Kokoro ONNX / Sherpa HI** | `_stage03e` / `_stage03_remediation` | **EXCLUDED / BLOCKED** | Kokoro `13–14x` RTF | Kokoro too slow for live CPU; Sherpa 2.0.4 lacks Devanagari frontend. |
| **OpenCV YuNet (`2023mar`)** | `_stage03d\models\face_detection_yunet_2023mar.onnx` (`_stage03d` `cv2 5.1.0.95`) | **PASS** | `< 50 ms` | Multi-face detection (`normal` & `0.45x` low-light). |
| **OpenCV SFace (`2021dec`)** | `_stage03d\models\face_recognition_sface_2021dec.onnx` | **PASS WITH LIMITS** | `~50–100 ms` | `0.9263` aligned vs `0.3209` unknown; degrades on `0.45x` low-light small faces; no 2D anti-spoofing. |
| **MediaPipe Face Landmarker** | `_stage03d\models\face_landmarker.task` (`_stage03d` `mediapipe 1.4.0`) | **PASS (YuNet-crop)** | `~25 ms/face` | Must crop YuNet boxes (`45%` margin) and upscale `>= 256px` RGB; outputs 478 landmarks + 52 blendshapes. |
| **Stage 04/05 Core** | `TL_AI_PRODUCTION\src\{brain,memory,integrations,interface}` | **PASS (`47/47`)** | `ResourceGuard >= 3.00 GiB` | Isolated Python venvs (`_stage03b`, `_stage03d`, `_stage03_remediation`) bridged via clean worker subprocesses. |
