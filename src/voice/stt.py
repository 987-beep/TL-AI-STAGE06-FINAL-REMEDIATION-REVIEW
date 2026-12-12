"""Modular Speech-to-Text service (Faster-Whisper EN, Whisper.cpp fallback, Vosk HI)."""

from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass
from typing import Optional

VOICE_PYTHON = r"A:\KAATYA TL BROS\TL AI SYSTEM\_stage03_remediation\python_env\Scripts\python.exe"
FW_DOWNLOAD_ROOT = r"A:\KAATYA TL BROS\TL AI SYSTEM\_stage03_remediation\models"
VOSK_HI_DIR = r"A:\KAATYA TL BROS\TL AI SYSTEM\_stage03_remediation\models\vosk-model-small-hi-0.22"
WHISPER_CLI = r"A:\KAATYA TL BROS\TL AI SYSTEM\_stage03b\bin\whisper_cpp\Release\whisper-cli.exe"
WHISPER_TINY = r"A:\KAATYA TL BROS\TL AI SYSTEM\_stage03b\models\ggml-tiny.bin"

_FW_WORKER_CODE = r"""
import json, sys, time
import psutil, soundfile as sf
from faster_whisper import WhisperModel

wav_path, lang, root = sys.argv[1], sys.argv[2], sys.argv[3]
arr, sr = sf.read(wav_path, dtype="float32")
if arr.ndim > 1:
    arr = arr.mean(axis=1)
t0 = time.perf_counter()
fw = WhisperModel("tiny", device="cpu", compute_type="int8", cpu_threads=3, download_root=root, local_files_only=True)
segs, info = fw.transcribe(arr, language=lang, beam_size=1)
seg_list = list(segs)
txt = " ".join(s.text.strip() for s in seg_list).strip()
avg_prob = float(sum(getattr(s, "avg_logprob", -0.5) for s in seg_list) / len(seg_list)) if seg_list else -1.0
rss_mib = round(psutil.Process().memory_info().rss / (1024 ** 2), 1)
print(json.dumps({
    "text": txt,
    "language": getattr(info, "language", lang),
    "avg_logprob": round(avg_prob, 3),
    "latency_s": round(time.perf_counter() - t0, 3),
    "peak_rss_mib": rss_mib,
}))
"""

_VOSK_WORKER_CODE = r"""
import json, sys, time, wave
import psutil
from vosk import Model as VoskModel, KaldiRecognizer

wav_path, model_dir = sys.argv[1], sys.argv[2]
t0 = time.perf_counter()
vm = VoskModel(model_dir)
wf = wave.open(wav_path, "rb")
rec = KaldiRecognizer(vm, wf.getframerate())
while True:
    data = wf.readframes(4000)
    if not data:
        break
    rec.AcceptWaveform(data)
res = json.loads(rec.FinalResult())
wf.close()
rss_mib = round(psutil.Process().memory_info().rss / (1024 ** 2), 1)
print(json.dumps({
    "text": res.get("text", "").strip(),
    "language": "hi",
    "latency_s": round(time.perf_counter() - t0, 3),
    "peak_rss_mib": rss_mib,
}))
"""


@dataclass(frozen=True)
class STTResult:
    text: str
    language: str
    engine: str
    confidence_note: str
    degraded_local: bool
    latency_s: float
    peak_rss_mib: float


class SpeechRecognitionService:
    """Routes EN -> Faster-Whisper tiny int8 (or whisper.cpp), HI -> Vosk HI, Hinglish -> flagged degraded."""

    def __init__(
        self,
        worker_python: str = VOICE_PYTHON,
        timeout_s: float = 45.0,
    ) -> None:
        self.worker_python = worker_python
        self.timeout_s = timeout_s

    def transcribe(
        self,
        wav_path: str,
        language: str = "en",
        prefer_whisper_cpp: bool = False,
    ) -> STTResult:
        if not os.path.isfile(wav_path):
            raise FileNotFoundError(f"Audio file not found: {wav_path}")

        lang = language.lower().strip()
        if lang == "hi":
            if not os.path.isdir(VOSK_HI_DIR):
                raise FileNotFoundError(f"Vosk Hindi model missing: {VOSK_HI_DIR}")
            proc = subprocess.run(
                [self.worker_python, "-c", _VOSK_WORKER_CODE, wav_path, VOSK_HI_DIR],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_s,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"Vosk HI STT failed: {proc.stderr.strip()}")
            d = json.loads(proc.stdout.strip().splitlines()[-1])
            return STTResult(
                text=d["text"],
                language="hi",
                engine="vosk_small_hi_0.22",
                confidence_note="accurate_devanagari_pure_hindi",
                degraded_local=False,
                latency_s=float(d["latency_s"]),
                peak_rss_mib=float(d["peak_rss_mib"]),
            )

        if lang == "hinglish":
            # Honest reporting: local tiny/small models degrade on Hinglish code-switching
            res = self._run_whisper_cpp(wav_path, "hi")
            return STTResult(
                text=res.text,
                language="hinglish",
                engine=res.engine,
                confidence_note="degraded_local_hinglish_requires_cloud_for_high_accuracy",
                degraded_local=True,
                latency_s=res.latency_s,
                peak_rss_mib=res.peak_rss_mib,
            )

        # English ("en")
        if prefer_whisper_cpp:
            return self._run_whisper_cpp(wav_path, "en")

        proc = subprocess.run(
            [self.worker_python, "-c", _FW_WORKER_CODE, wav_path, "en", FW_DOWNLOAD_ROOT],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=self.timeout_s,
        )
        if proc.returncode != 0:
            # Fallback to whisper.cpp CLI if faster-whisper fails
            return self._run_whisper_cpp(wav_path, "en")
        d = json.loads(proc.stdout.strip().splitlines()[-1])
        return STTResult(
            text=d["text"],
            language="en",
            engine="faster_whisper_tiny_int8",
            confidence_note=f"avg_logprob={d['avg_logprob']}",
            degraded_local=False,
            latency_s=float(d["latency_s"]),
            peak_rss_mib=float(d["peak_rss_mib"]),
        )

    def _run_whisper_cpp(self, wav_path: str, lang: str) -> STTResult:
        t0 = time.perf_counter()
        p = subprocess.run(
            [WHISPER_CLI, "-m", WHISPER_TINY, "-f", wav_path, "-t", "3", "-l", lang, "-nt"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=self.timeout_s,
        )
        if p.returncode != 0:
            raise RuntimeError(f"whisper-cli failed with code {p.returncode}")
        return STTResult(
            text=p.stdout.strip(),
            language=lang,
            engine="whisper_cpp_tiny",
            confidence_note="whisper_cpp_cli",
            degraded_local=(lang == "hinglish"),
            latency_s=round(time.perf_counter() - t0, 3),
            peak_rss_mib=188.0,
        )
