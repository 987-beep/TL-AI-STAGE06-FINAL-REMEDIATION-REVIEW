# TL AI SYSTEM — Stage 06 Honest Hardware & Latency Benchmark Report

**Script:** `evidence/benchmark_stage06.py`  
**Raw Evidence:** `evidence/stage06_benchmarks.json`  
**Timestamp (UTC):** `2026-12-12T11:12:53Z`  
**Host:** Windows 10 Home 22H2, Intel Core i3-6100T (2C/4T, 3.20 GHz), 15.88 GiB RAM, Intel HD Graphics 530  
**RAM Before / After:** `5.47 GiB` -> `5.44 GiB` available (`65.5%` -> `65.8%` used); CPU `35.7%` -> `50.8%`

## 1. Hardware Device Inventory

- **Cameras Detected:** `[0]` (`Lenovo EasyCamera`)
- **Playback Devices:** `[0] Speakers (Realtek High Definiti`
- **Capture (Microphone) Devices:** `[]` (**None attached** — mic live capture recorded as `NOT_RUN_NO_MIC_DEVICE`)

## 2. Classified Component & End-to-End Benchmarks

| Component / Flow | Classification | Measured Result |
|---|---|---|
| **Camera (`Lenovo EasyCamera`, idx 0)** | `real_hardware_camera` | Startup `2140.11 ms`, first frame `31.68 ms` (`5530` bytes), verified shutdown `304.45 ms` (`OFF`) |
| **Microphone Capture** | `hardware_not_present_NOT_RUN` | `NOT_RUN_NO_MIC_DEVICE` (`waveInGetNumDevs() == 0`) |
| **Silero VAD** | `recorded_audio_and_synthetic_silence` | Silence `8.53 ms` (`62.0 MiB`), EN speech `20.29 ms` (`62.2 MiB`, `66` chunks) |
| **STT (EN)** | `recorded_audio` | `faster_whisper_tiny_int8`: `1.771 s`, `157.6 MiB`, `degraded_local=false` |
| **STT (HI)** | `recorded_audio` | `vosk_small_hi_0.22`: `2.322 s`, `199.0 MiB`, `degraded_local=false` |
| **STT (Hinglish)** | `recorded_audio` | `whisper_cpp_tiny`: `23.126 s`, `188.0 MiB`, `degraded_local=true` |
| **Speaker ID (Mel-scale + Vault)** | `recorded_audio_persistent_dpapi_vault` | Enroll `1163.47 ms`; same `1.0` (`96.81 ms`, `93.9 MiB`); trimmed `0.9623` (`85.79 ms`); `michael=0.0936`, `daniel=0.0088`, `hi_alpha=0.3595` (`unknown`) |
| **Piper EN TTS + Real Playback** | `real_hardware_speaker` | Synthesis `5.003 s` (`155296` bytes), played `3.537 s` (`playback_status="played"`) |
| **Hindi Local TTS** | `local_capability_check` | `status="unsupported_language"` (honest refusal) |
| **Active Mid-Playback Barge-In** | `real_hardware_speaker` | `waveOutReset` stop latency `18.49 ms`, `playback_result="interrupted"` after `0.018 s` |
| **BiometricVault (DPAPI + AES-256-GCM)** | `real_crypto_subprocess` | Enroll `218.48 ms`, decrypt `180.43 ms` |
| **Vision Pipeline (2-face + 478 lm)** | `synthetic_two_person_composite_from_real_photos` | `353.57 ms`, `233.0 MiB`, `["matched", "unknown"]`; low-light (`46.2` luma) -> `["uncertain", "unknown"]` |
| **Multimodal CentralBrain** | `local_central_brain_with_structured_context` | `10383.71 ms`, `qwen2_5_1_5b_instruct`, `context_sent_to_brain=true`, reasoned accurately over 2 visible faces & cues |
