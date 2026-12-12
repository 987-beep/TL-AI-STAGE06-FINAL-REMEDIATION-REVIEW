"""Real Windows winmm.dll audio capture (microphone) and playback (speaker) with immediate stop."""

from __future__ import annotations

import collections
import ctypes
from ctypes import wintypes
import os
import threading
import time
import wave
from dataclasses import dataclass
from enum import Enum
from typing import Deque, List, Optional

winmm = ctypes.windll.winmm

WAVE_FORMAT_PCM = 1
CALLBACK_NULL = 0x00000000
WHDR_DONE = 0x00000001
MMSYSERR_NOERROR = 0


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [
        ("wFormatTag", wintypes.WORD),
        ("nChannels", wintypes.WORD),
        ("nSamplesPerSec", wintypes.DWORD),
        ("nAvgBytesPerSec", wintypes.DWORD),
        ("nBlockAlign", wintypes.WORD),
        ("wBitsPerSample", wintypes.WORD),
        ("cbSize", wintypes.WORD),
    ]


class WAVEHDR(ctypes.Structure):
    _fields_ = [
        ("lpData", ctypes.c_char_p),
        ("dwBufferLength", wintypes.DWORD),
        ("dwBytesRecorded", wintypes.DWORD),
        ("dwUser", ctypes.c_size_t),
        ("dwFlags", wintypes.DWORD),
        ("dwLoops", wintypes.DWORD),
        ("lpNext", ctypes.c_void_p),
        ("reserved", ctypes.c_size_t),
    ]


class WAVEINCAPSW(ctypes.Structure):
    _fields_ = [
        ("wMid", wintypes.WORD),
        ("wPid", wintypes.WORD),
        ("vDriverVersion", wintypes.UINT),
        ("szPname", wintypes.WCHAR * 32),
        ("dwFormats", wintypes.DWORD),
        ("wChannels", wintypes.WORD),
        ("wReserved1", wintypes.WORD),
    ]


class WAVEOUTCAPSW(ctypes.Structure):
    _fields_ = [
        ("wMid", wintypes.WORD),
        ("wPid", wintypes.WORD),
        ("vDriverVersion", wintypes.UINT),
        ("szPname", wintypes.WCHAR * 32),
        ("dwFormats", wintypes.DWORD),
        ("wChannels", wintypes.WORD),
        ("wReserved1", wintypes.WORD),
        ("dwSupport", wintypes.DWORD),
    ]


@dataclass(frozen=True)
class AudioDeviceInfo:
    device_id: int
    name: str
    channels: int


class MicState(str, Enum):
    OFF = "OFF"
    ACTIVE = "ACTIVE"
    STOPPING = "STOPPING"
    ERROR = "ERROR"


class PlaybackState(str, Enum):
    IDLE = "IDLE"
    PLAYING = "PLAYING"
    STOPPING = "STOPPING"
    INTERRUPTED = "INTERRUPTED"
    ERROR = "ERROR"


def list_capture_devices() -> List[AudioDeviceInfo]:
    count = int(winmm.waveInGetNumDevs())
    out: List[AudioDeviceInfo] = []
    for i in range(count):
        caps = WAVEINCAPSW()
        if winmm.waveInGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == MMSYSERR_NOERROR:
            out.append(AudioDeviceInfo(device_id=i, name=caps.szPname, channels=int(caps.wChannels)))
    return out


def list_playback_devices() -> List[AudioDeviceInfo]:
    count = int(winmm.waveOutGetNumDevs())
    out: List[AudioDeviceInfo] = []
    for i in range(count):
        caps = WAVEOUTCAPSW()
        if winmm.waveOutGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == MMSYSERR_NOERROR:
            out.append(AudioDeviceInfo(device_id=i, name=caps.szPname, channels=int(caps.wChannels)))
    return out


@dataclass(frozen=True)
class MicStatus:
    state: MicState
    active: bool
    device_id: int
    sample_rate: int
    channels: int
    owner_user_id: Optional[str] = None
    buffered_chunks: int = 0
    last_error: Optional[str] = None


class MicrophoneCaptureService:
    """Explicit opt-in microphone capture via Windows winmm waveIn (OFF by default)."""

    def __init__(self, max_chunks: int = 100) -> None:
        self._lock = threading.RLock()
        self._state = MicState.OFF
        self._device_id = 0
        self._sample_rate = 16000
        self._channels = 1
        self._owner_user_id: Optional[str] = None
        self._last_error: Optional[str] = None
        self._max_chunks = max(5, max_chunks)
        self._chunks: Deque[bytes] = collections.deque(maxlen=self._max_chunks)
        self._hwavein = ctypes.c_void_p()
        self._capture_thread: Optional[threading.Thread] = None
        self._stop_ev = threading.Event()

    def get_status(self) -> MicStatus:
        with self._lock:
            return MicStatus(
                state=self._state,
                active=(self._state == MicState.ACTIVE),
                device_id=self._device_id,
                sample_rate=self._sample_rate,
                channels=self._channels,
                owner_user_id=self._owner_user_id,
                buffered_chunks=len(self._chunks),
                last_error=self._last_error,
            )

    def enable_microphone(
        self,
        explicit_user_enable: bool,
        device_id: int = 0,
        sample_rate: int = 16000,
        channels: int = 1,
        owner_user_id: Optional[str] = None,
        max_duration_s: float = 15.0,
    ) -> MicStatus:
        if not explicit_user_enable:
            raise PermissionError("Microphone cannot be enabled without explicit user permission")

        devices = list_capture_devices()
        if not devices or device_id < 0 or device_id >= len(devices):
            with self._lock:
                self._state = MicState.ERROR
                self._last_error = (
                    "No microphone capture device available"
                    if not devices
                    else f"Invalid microphone device_id={device_id}"
                )
            raise RuntimeError(self._last_error)

        with self._lock:
            if self._state == MicState.ACTIVE:
                self.immediate_shutdown()

            self._device_id = device_id
            self._sample_rate = sample_rate
            self._channels = channels
            self._owner_user_id = owner_user_id
            self._last_error = None
            self._chunks.clear()
            self._stop_ev.clear()

            wfx = WAVEFORMATEX(
                wFormatTag=WAVE_FORMAT_PCM,
                nChannels=channels,
                nSamplesPerSec=sample_rate,
                nAvgBytesPerSec=sample_rate * channels * 2,
                nBlockAlign=channels * 2,
                wBitsPerSample=16,
                cbSize=0,
            )
            hwi = ctypes.c_void_p()
            rc = winmm.waveInOpen(ctypes.byref(hwi), device_id, ctypes.byref(wfx), 0, 0, CALLBACK_NULL)
            if rc != MMSYSERR_NOERROR:
                self._state = MicState.ERROR
                self._last_error = f"waveInOpen failed with code {rc}"
                raise RuntimeError(self._last_error)

            self._hwavein = hwi
            self._state = MicState.ACTIVE
            t = threading.Thread(
                target=self._capture_loop,
                args=(hwi, max(1.0, min(30.0, max_duration_s))),
                daemon=True,
                name="MicCapture",
            )
            self._capture_thread = t
            t.start()
            return self.get_status()

    def _capture_loop(self, hwi: ctypes.c_void_p, max_duration_s: float) -> None:
        chunk_bytes = int(self._sample_rate * self._channels * 2 * 0.1)  # 100ms chunks
        buf_count = 4
        buffers = [ctypes.create_string_buffer(chunk_bytes) for _ in range(buf_count)]
        headers = [WAVEHDR(lpData=ctypes.cast(b, ctypes.c_char_p), dwBufferLength=chunk_bytes) for b in buffers]
        try:
            for hdr in headers:
                winmm.waveInPrepareHeader(hwi, ctypes.byref(hdr), ctypes.sizeof(hdr))
                winmm.waveInAddBuffer(hwi, ctypes.byref(hdr), ctypes.sizeof(hdr))
            winmm.waveInStart(hwi)
            deadline = time.perf_counter() + max_duration_s
            while not self._stop_ev.is_set() and time.perf_counter() < deadline:
                for hdr in headers:
                    if hdr.dwFlags & WHDR_DONE:
                        if hdr.dwBytesRecorded > 0:
                            data = ctypes.string_at(hdr.lpData, hdr.dwBytesRecorded)
                            with self._lock:
                                self._chunks.append(data)
                        hdr.dwFlags &= ~WHDR_DONE
                        hdr.dwBytesRecorded = 0
                        if not self._stop_ev.is_set():
                            winmm.waveInAddBuffer(hwi, ctypes.byref(hdr), ctypes.sizeof(hdr))
                time.sleep(0.02)
        except Exception as exc:
            with self._lock:
                self._last_error = str(exc)
                self._state = MicState.ERROR
        finally:
            try:
                winmm.waveInStop(hwi)
                winmm.waveInReset(hwi)
                for hdr in headers:
                    winmm.waveInUnprepareHeader(hwi, ctypes.byref(hdr), ctypes.sizeof(hdr))
                winmm.waveInClose(hwi)
            except Exception:
                pass
            with self._lock:
                if self._state == MicState.ACTIVE:
                    self._state = MicState.OFF
                self._hwavein = ctypes.c_void_p()

    def drain_pcm(self) -> bytes:
        with self._lock:
            out = b"".join(self._chunks)
            self._chunks.clear()
            return out

    def immediate_shutdown(self, timeout_s: float = 2.0) -> MicStatus:
        with self._lock:
            if self._state == MicState.OFF and not self._hwavein.value:
                self._chunks.clear()
                self._owner_user_id = None
                return self.get_status()
            self._state = MicState.STOPPING
            self._stop_ev.set()
            t = self._capture_thread
        if t is not None and t.is_alive():
            t.join(timeout=timeout_s)
        with self._lock:
            self._chunks.clear()
            self._owner_user_id = None
            if t is not None and t.is_alive():
                self._state = MicState.ERROR
                self._last_error = "Microphone capture thread failed to stop"
            else:
                self._capture_thread = None
                self._state = MicState.OFF
                self._last_error = None
            return self.get_status()


@dataclass(frozen=True)
class PlaybackResult:
    status: str  # played | interrupted | device_unavailable | error
    device_id: int
    device_name: str
    duration_s: float
    generation_id: int
    error: Optional[str] = None


class AudioPlaybackService:
    """Real Windows winmm waveOut playback with device selection, bounded state & immediate stop."""

    def __init__(self, device_id: int = 0) -> None:
        self._lock = threading.RLock()
        self._device_id = device_id
        self._state = PlaybackState.IDLE
        self._generation_id = 0
        self._active_hwo: Optional[ctypes.c_void_p] = None
        self._stop_ev = threading.Event()

    @property
    def state(self) -> PlaybackState:
        with self._lock:
            return self._state

    @property
    def generation_id(self) -> int:
        with self._lock:
            return self._generation_id

    def stop_playback(self) -> bool:
        with self._lock:
            self._generation_id += 1
            self._stop_ev.set()
            hwo = self._active_hwo
            was_playing = self._state == PlaybackState.PLAYING
            if was_playing:
                self._state = PlaybackState.STOPPING
        if hwo is not None and hwo.value:
            try:
                winmm.waveOutReset(hwo)
            except Exception:
                pass
        return was_playing

    def play_wav(
        self,
        wav_path: str,
        device_id: Optional[int] = None,
        expected_generation: Optional[int] = None,
        max_duration_s: float = 30.0,
    ) -> PlaybackResult:
        dev_id = self._device_id if device_id is None else device_id
        devices = list_playback_devices()
        if not devices or dev_id < 0 or dev_id >= len(devices):
            with self._lock:
                self._state = PlaybackState.ERROR
            return PlaybackResult(
                status="device_unavailable",
                device_id=dev_id,
                device_name="none",
                duration_s=0.0,
                generation_id=self.generation_id,
                error="No playback audio device available" if not devices else f"Invalid playback device_id={dev_id}",
            )

        if not os.path.isfile(wav_path):
            return PlaybackResult(
                status="error",
                device_id=dev_id,
                device_name=devices[dev_id].name,
                duration_s=0.0,
                generation_id=self.generation_id,
                error=f"WAV file not found: {wav_path}",
            )

        with wave.open(wav_path, "rb") as wf:
            channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            framerate = wf.getframerate()
            pcm_data = wf.readframes(wf.getnframes())

        if not pcm_data:
            return PlaybackResult("error", dev_id, devices[dev_id].name, 0.0, self.generation_id, "Empty WAV")

        with self._lock:
            if expected_generation is not None and expected_generation != self._generation_id:
                return PlaybackResult("interrupted", dev_id, devices[dev_id].name, 0.0, self._generation_id)
            self._stop_ev.clear()
            my_gen = self._generation_id
            wfx = WAVEFORMATEX(
                wFormatTag=WAVE_FORMAT_PCM,
                nChannels=channels,
                nSamplesPerSec=framerate,
                nAvgBytesPerSec=framerate * channels * sampwidth,
                nBlockAlign=channels * sampwidth,
                wBitsPerSample=sampwidth * 8,
                cbSize=0,
            )
            hwo = ctypes.c_void_p()
            rc = winmm.waveOutOpen(ctypes.byref(hwo), dev_id, ctypes.byref(wfx), 0, 0, CALLBACK_NULL)
            if rc != MMSYSERR_NOERROR:
                self._state = PlaybackState.ERROR
                return PlaybackResult(
                    status="error",
                    device_id=dev_id,
                    device_name=devices[dev_id].name,
                    duration_s=0.0,
                    generation_id=my_gen,
                    error=f"waveOutOpen failed with code {rc}",
                )
            self._active_hwo = hwo
            self._state = PlaybackState.PLAYING

        t0 = time.perf_counter()
        buf = ctypes.create_string_buffer(pcm_data, len(pcm_data))
        hdr = WAVEHDR(lpData=ctypes.cast(buf, ctypes.c_char_p), dwBufferLength=len(pcm_data))
        interrupted = False
        try:
            rc_prep = winmm.waveOutPrepareHeader(hwo, ctypes.byref(hdr), ctypes.sizeof(hdr))
            if rc_prep != MMSYSERR_NOERROR:
                raise RuntimeError(f"waveOutPrepareHeader failed: {rc_prep}")
            rc_write = winmm.waveOutWrite(hwo, ctypes.byref(hdr), ctypes.sizeof(hdr))
            if rc_write != MMSYSERR_NOERROR:
                raise RuntimeError(f"waveOutWrite failed: {rc_write}")

            deadline = time.perf_counter() + max_duration_s
            while not (hdr.dwFlags & WHDR_DONE):
                if self._stop_ev.is_set() or self.generation_id != my_gen:
                    interrupted = True
                    winmm.waveOutReset(hwo)
                    break
                if time.perf_counter() >= deadline:
                    interrupted = True
                    winmm.waveOutReset(hwo)
                    break
                time.sleep(0.01)
        except Exception as exc:
            with self._lock:
                self._state = PlaybackState.ERROR
                self._active_hwo = None
            try:
                winmm.waveOutReset(hwo)
                winmm.waveOutUnprepareHeader(hwo, ctypes.byref(hdr), ctypes.sizeof(hdr))
                winmm.waveOutClose(hwo)
            except Exception:
                pass
            return PlaybackResult("error", dev_id, devices[dev_id].name, round(time.perf_counter() - t0, 3), my_gen, str(exc))

        try:
            winmm.waveOutUnprepareHeader(hwo, ctypes.byref(hdr), ctypes.sizeof(hdr))
            winmm.waveOutClose(hwo)
        except Exception:
            pass

        with self._lock:
            self._active_hwo = None
            self._state = PlaybackState.INTERRUPTED if interrupted else PlaybackState.IDLE

        return PlaybackResult(
            status="interrupted" if interrupted else "played",
            device_id=dev_id,
            device_name=devices[dev_id].name,
            duration_s=round(time.perf_counter() - t0, 3),
            generation_id=my_gen,
        )
