"""Stage 06 Honest Hardware, Voice, Vision & Multimodal Benchmark Script."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import wave

import psutil

PROD_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROD_ROOT not in sys.path:
    sys.path.insert(0, PROD_ROOT)

from src.brain.central_brain import CentralBrain
from src.brain.model_registry import ModelRegistry
from src.brain.multimodal import MultimodalContextService, MultimodalObservation
from src.brain.personality import PersonalityProfile
from src.brain.resource_guard import ResourceGuard
from src.memory.memory_store import MemoryStore
from src.vision.biometric_vault import BiometricVault
from src.vision.camera import VISION_PYTHON, CameraService, CameraState
from src.vision.pipeline import VisionPipelineService
from src.voice.audio_io import AudioPlaybackService, PlaybackState, list_capture_devices, list_playback_devices
from src.voice.speaker import SpeakerIdentificationService
from src.voice.stt import SpeechRecognitionService
from src.voice.tts import SpeechSynthesisService
from src.voice.turn_manager import VoiceService
from src.voice.vad import VoiceActivityService

WAV_EN = r"A:\KAATYA TL BROS\TL AI SYSTEM\_stage03e\audio\en_cmd_heart_16k.wav"
WAV_EN_TRIM = r"A:\KAATYA TL BROS\TL AI SYSTEM\_stage03_remediation\audio\vad_trimmed_en.wav"
WAV_MICHAEL = r"A:\KAATYA TL BROS\TL AI SYSTEM\_stage03e\audio\en_long_michael_16k.wav"
WAV_DANIEL = r"A:\KAATYA TL BROS\TL AI SYSTEM\_stage03e\audio\en_spk3_daniel_16k.wav"
WAV_HI = r"A:\KAATYA TL BROS\TL AI SYSTEM\_stage03e\audio\hi_alpha_16k.wav"
WAV_HINGLISH = r"A:\KAATYA TL BROS\TL AI SYSTEM\_stage03e\audio\hinglish_raw_16k.wav"
IMG_P1 = r"A:\KAATYA TL BROS\TL AI SYSTEM\_stage03_remediation\test_images\opencv_lena_or_face1.jpg"
IMG_P2 = r"A:\KAATYA TL BROS\TL AI SYSTEM\_stage03_remediation\test_images\opencv_messi.jpg"


def _write_silence_wav(path: str, duration_s: float = 1.0, sr: int = 16000) -> None:
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(b"\x00\x00" * int(duration_s * sr))


def _host_snapshot() -> dict:
    vm = psutil.virtual_memory()
    return {
        "cpu_percent": psutil.cpu_percent(interval=0.5),
        "ram_total_gib": round(vm.total / (1024 ** 3), 2),
        "ram_available_gib": round(vm.available / (1024 ** 3), 2),
        "ram_percent_used": vm.percent,
    }


def main() -> None:
    ResourceGuard.reset_for_tests(force=True)
    cap_devs = list_capture_devices()
    pb_devs = list_playback_devices()

    report: dict = {
        "stage": "06_remediation",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "host_before": _host_snapshot(),
        "hardware_inventory": {
            "capture_devices": [{"id": d.device_id, "name": d.name} for d in cap_devs],
            "playback_devices": [{"id": d.device_id, "name": d.name} for d in pb_devs],
            "cameras_detected": CameraService().discover_cameras(),
        },
        "voice": {},
        "vision": {},
        "multimodal": {},
    }

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        # 1. Microphone hardware check
        report["voice"]["microphone_hardware"] = {
            "test_classification": "hardware_not_present_NOT_RUN" if not cap_devs else "real_hardware_mic",
            "status": "NOT_RUN_NO_MIC_DEVICE" if not cap_devs else "available",
        }

        # 2. VAD (recorded WAV + silence)
        vad = VoiceActivityService()
        sil_wav = os.path.join(tmp, "silence.wav")
        _write_silence_wav(sil_wav, 1.0)
        v_sil = vad.detect_speech(sil_wav)
        v_en = vad.detect_speech(WAV_EN)
        report["voice"]["vad"] = {
            "test_classification": "recorded_audio_and_synthetic_silence",
            "silence": {"speech_detected": v_sil.speech_detected, "latency_ms": v_sil.latency_ms, "peak_rss_mib": v_sil.peak_rss_mib},
            "en_speech": {"speech_detected": v_en.speech_detected, "speech_chunks": v_en.speech_chunks, "latency_ms": v_en.latency_ms, "peak_rss_mib": v_en.peak_rss_mib},
        }

        # 3. STT (recorded audio)
        stt = SpeechRecognitionService()
        s_en = stt.transcribe(WAV_EN, language="en")
        s_hi = stt.transcribe(WAV_HI, language="hi")
        s_hg = stt.transcribe(WAV_HINGLISH, language="hinglish")
        report["voice"]["stt"] = {
            "test_classification": "recorded_audio",
            "en": {"engine": s_en.engine, "text": s_en.text, "latency_s": s_en.latency_s, "peak_rss_mib": s_en.peak_rss_mib, "degraded_local": s_en.degraded_local},
            "hi": {"engine": s_hi.engine, "text": s_hi.text, "latency_s": s_hi.latency_s, "peak_rss_mib": s_hi.peak_rss_mib, "degraded_local": s_hi.degraded_local},
            "hinglish": {"engine": s_hg.engine, "text": s_hg.text, "latency_s": s_hg.latency_s, "peak_rss_mib": s_hg.peak_rss_mib, "degraded_local": s_hg.degraded_local},
        }

        # 4. Speaker ID (persistent BiometricVault + multi-speaker discrimination)
        bio_vault = BiometricVault(os.path.join(tmp, "bench_bio.sqlite"), dek_path=os.path.join(tmp, "bench_bio.dpapi"))
        spk = SpeakerIdentificationService(vault=bio_vault)
        t0 = time.perf_counter()
        dim = spk.enroll_speaker("heart", WAV_EN, explicit_consent=True, actor_user_id="heart")
        enroll_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        m_same = spk.identify_speaker(WAV_EN)
        m_trim = spk.identify_speaker(WAV_EN_TRIM)
        m_mic = spk.identify_speaker(WAV_MICHAEL)
        m_dan = spk.identify_speaker(WAV_DANIEL)
        m_hi = spk.identify_speaker(WAV_HI)
        report["voice"]["speaker_id"] = {
            "test_classification": "recorded_audio_persistent_dpapi_vault",
            "embedding_dim": dim,
            "enroll_ms": enroll_ms,
            "same_recording": {"status": m_same.status, "similarity": m_same.similarity, "latency_ms": m_same.latency_ms, "peak_rss_mib": m_same.peak_rss_mib},
            "independent_trimmed": {"status": m_trim.status, "similarity": m_trim.similarity, "latency_ms": m_trim.latency_ms},
            "different_michael": {"status": m_mic.status, "similarity": m_mic.similarity},
            "different_daniel": {"status": m_dan.status, "similarity": m_dan.similarity},
            "different_hi_alpha": {"status": m_hi.status, "similarity": m_hi.similarity},
            "is_authentication": False,
        }

        # 5. TTS + Real Hardware Audio Playback & Mid-Speech Barge-in
        tts = SpeechSynthesisService()
        piper_wav = os.path.join(tmp, "piper.wav")
        t_piper = tts.synthesize("TL AI Stage 06 remediation complete.", output_wav=piper_wav, language="en", play_audio=bool(pb_devs))
        t_hi = tts.synthesize("Namaste.", output_wav=os.path.join(tmp, "hi.wav"), language="hi")

        barge_res = {"status": "NOT_RUN_NO_PLAYBACK_DEVICE"}
        if pb_devs:
            pb = AudioPlaybackService()
            pb_out = []
            th = threading.Thread(target=lambda: pb_out.append(pb.play_wav(sil_wav)))
            th.start()
            dl = time.perf_counter() + 1.0
            while pb.state != PlaybackState.PLAYING and time.perf_counter() < dl:
                time.sleep(0.01)
            t_b0 = time.perf_counter()
            pb.stop_playback()
            th.join(timeout=2.0)
            barge_ms = round((time.perf_counter() - t_b0) * 1000.0, 2)
            barge_res = {
                "test_classification": "real_hardware_speaker",
                "stop_latency_ms": barge_ms,
                "playback_result": pb_out[0].status if pb_out else "none",
                "played_before_stop_s": pb_out[0].duration_s if pb_out else 0.0,
            }

        report["voice"]["tts_and_playback"] = {
            "piper_en": {
                "test_classification": "real_hardware_speaker" if pb_devs else "headless_wav_only",
                "status": t_piper.status,
                "synthesis_s": t_piper.latency_s,
                "audio_bytes": t_piper.audio_bytes,
                "playback_status": t_piper.playback_status,
                "playback_device": t_piper.playback_device,
                "playback_duration_s": t_piper.playback_duration_s,
            },
            "hi_local": {"status": t_hi.status, "note": t_hi.note},
            "active_barge_in": barge_res,
        }

        # 6. Real Camera Hardware Benchmark
        cam = CameraService(max_queue_size=2)
        cam_devs = cam.discover_cameras()
        if 0 in cam_devs:
            t_c0 = time.perf_counter()
            st_on = cam.enable_camera(explicit_user_enable=True, camera_index=0, target_fps=5.0, owner_user_id="bench")
            cam_start_ms = round((time.perf_counter() - t_c0) * 1000.0, 2)
            cam_jpg = os.path.join(tmp, "real_cam_bench.jpg")
            t_f0 = time.perf_counter()
            cap_ok = cam.capture_frame(cam_jpg)
            cam_acq_ms = round((time.perf_counter() - t_f0) * 1000.0, 2)
            t_s0 = time.perf_counter()
            st_off = cam.immediate_shutdown()
            cam_stop_ms = round((time.perf_counter() - t_s0) * 1000.0, 2)
            report["vision"]["real_camera_hardware"] = {
                "test_classification": "real_hardware_camera",
                "camera_index": 0,
                "startup_ms": cam_start_ms,
                "first_frame_ms": cam_acq_ms,
                "capture_ok": cap_ok,
                "frame_bytes": os.path.getsize(cam_jpg) if cap_ok else 0,
                "shutdown_ms": cam_stop_ms,
                "final_state": st_off.state.value,
            }
        else:
            report["vision"]["real_camera_hardware"] = {"test_classification": "hardware_not_present_NOT_RUN"}

        # 7. Vision Pipeline (2-person composite + low-light + BiometricVault DPAPI/AES-256-GCM)
        p1_path = os.path.join(tmp, "p1.jpg")
        comp_path = os.path.join(tmp, "comp2.jpg")
        low_path = os.path.join(tmp, "comp2_low.jpg")
        prep_code = (
            "import cv2, numpy as np, sys\n"
            "im1 = cv2.resize(cv2.imread(sys.argv[1]), (320, 320))\n"
            "im2 = cv2.resize(cv2.imread(sys.argv[2]), (320, 320))\n"
            "cv2.imwrite(sys.argv[3], im1)\n"
            "comp = np.hstack([im1, im2])\n"
            "cv2.imwrite(sys.argv[4], comp)\n"
            "cv2.imwrite(sys.argv[5], (comp.astype(np.float32) * 0.45).clip(0, 255).astype(np.uint8))\n"
        )
        subprocess.run([VISION_PYTHON, "-c", prep_code, IMG_P1, IMG_P2, p1_path, comp_path, low_path], check=True)

        vis = VisionPipelineService(vault=bio_vault)
        emb = vis.extract_single_face_embedding(p1_path)
        t0 = time.perf_counter()
        bio_vault.enroll("bench_user", emb, explicit_consent=True, modality="face", actor_user_id="bench_user")
        vault_enc_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        t0 = time.perf_counter()
        _ = bio_vault.get_all_active_templates(modality="face")
        vault_dec_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        f_comp = vis.analyze_frame(comp_path)
        f_low = vis.analyze_frame(low_path)
        report["vision"]["pipeline"] = {
            "test_classification": "synthetic_two_person_composite_from_real_photos",
            "vault_dpapi_aesgcm": {"enroll_ms": vault_enc_ms, "decrypt_ms": vault_dec_ms},
            "two_person_composite": {
                "face_count": f_comp.face_count,
                "total_ms": f_comp.total_ms,
                "peak_rss_mib": f_comp.peak_rss_mib,
                "statuses": [fc.identity_status for fc in f_comp.faces],
            },
            "low_light": {
                "low_light": f_low.low_light,
                "mean_luma": f_low.mean_luma,
                "statuses": [fc.identity_status for fc in f_low.faces],
            },
        }

        # 8. Multimodal CentralBrain integration
        reg = ModelRegistry.from_json(os.path.join(PROD_ROOT, "model_registry", "selected_models.json"))
        pers = PersonalityProfile.from_json(os.path.join(PROD_ROOT, "config", "personality_profile.json"))
        mem = MemoryStore(":memory:")
        guard = ResourceGuard()
        brain = CentralBrain(reg, guard, mem, personality=pers)
        mm = MultimodalContextService(brain=brain)
        t0 = time.perf_counter()
        mm_res = mm.process_observation(
            MultimodalObservation(
                authenticated_user_id="bench_user",
                conversation_id="bench_mm",
                text_input="Summarize who is currently visible.",
                stt_result=s_en,
                speaker_estimate=m_same,
                vision_frame=f_comp,
            )
        )
        report["multimodal"] = {
            "test_classification": "local_central_brain_with_structured_context",
            "total_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "model_used": mm_res.get("model_used"),
            "execution_target": mm_res.get("execution_target"),
            "context_sent_to_brain": mm_res.get("multimodal_metadata", {}).get("context_sent_to_brain"),
            "reply_preview": str(mm_res.get("reply", ""))[:160],
        }

        mem.close()
        bio_vault.close()

    ResourceGuard.reset_for_tests(force=True)
    report["host_after"] = _host_snapshot()

    out_path = os.path.join(PROD_ROOT, "evidence", "stage06_benchmarks.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
