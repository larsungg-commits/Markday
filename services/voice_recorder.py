"""Lightweight Windows microphone WAV recorder built on winmm.dll MCI."""
from __future__ import annotations

import ctypes
import io
import os
import queue
import sys
import tempfile
import threading
import time
import uuid
import wave


DEFAULT_MAX_DURATION_SEC = 30.0
MIN_AUDIO_BYTES = 64
_VIRTUAL_MIC_TOKENS = ("iriun", "droidcam", "manycam", "vb-audio", "virtual", "stereo mix", "стерео микшер")


class _WAVEINCAPSW(ctypes.Structure):
    _fields_ = [
        ("wMid", ctypes.c_ushort),
        ("wPid", ctypes.c_ushort),
        ("vDriverVersion", ctypes.c_uint),
        ("szPname", ctypes.c_wchar * 32),
        ("dwFormats", ctypes.c_uint),
        ("wChannels", ctypes.c_ushort),
        ("wReserved1", ctypes.c_ushort),
    ]


class _WAVEFORMATEX(ctypes.Structure):
    _fields_ = [
        ("wFormatTag", ctypes.c_ushort),
        ("nChannels", ctypes.c_ushort),
        ("nSamplesPerSec", ctypes.c_uint),
        ("nAvgBytesPerSec", ctypes.c_uint),
        ("nBlockAlign", ctypes.c_ushort),
        ("wBitsPerSample", ctypes.c_ushort),
        ("cbSize", ctypes.c_ushort),
    ]


class _WAVEHDR(ctypes.Structure):
    _fields_ = [
        ("lpData", ctypes.c_char_p),
        ("dwBufferLength", ctypes.c_uint),
        ("dwBytesRecorded", ctypes.c_uint),
        ("dwUser", ctypes.c_size_t),
        ("dwFlags", ctypes.c_uint),
        ("dwLoops", ctypes.c_uint),
        ("lpNext", ctypes.c_void_p),
        ("reserved", ctypes.c_size_t),
    ]


def _get_darwin_avfoundation():
    if sys.platform != "darwin":
        return None, None
    try:
        import AVFoundation  # type: ignore
        import Foundation  # type: ignore

        return AVFoundation, Foundation
    except Exception:
        return None, None


def list_input_devices() -> list[dict]:
    """Enumerates OS audio capture devices (Windows waveIn / macOS AVFoundation) and flags virtual mics."""
    if sys.platform == "darwin":
        avf, _ = _get_darwin_avfoundation()
        if avf is None:
            return []
        devices: list[dict] = []
        try:
            media_type = getattr(avf, "AVMediaTypeAudio", "soun")
            devs = avf.AVCaptureDevice.devicesWithMediaType_(media_type) or []
            for idx, dev in enumerate(devs):
                name = str(dev.localizedName() or "").strip()
                if name:
                    low = name.lower()
                    is_virt = any(tok in low for tok in _VIRTUAL_MIC_TOKENS + ("blackhole", "soundflower", "loopback"))
                    devices.append({"index": idx, "name": name, "is_virtual": is_virt})
        except Exception:
            pass
        return devices

    winmm = _get_winmm()
    if winmm is None or not hasattr(winmm, "waveInGetNumDevs") or not hasattr(winmm, "waveInGetDevCapsW"):
        return []
    devices: list[dict] = []
    try:
        count = int(winmm.waveInGetNumDevs())
        for idx in range(count):
            caps = _WAVEINCAPSW()
            if int(winmm.waveInGetDevCapsW(idx, ctypes.byref(caps), ctypes.sizeof(caps))) == 0:
                name = str(caps.szPname or "").strip()
                if name:
                    low = name.lower()
                    devices.append(
                        {
                            "index": idx,
                            "name": name,
                            "is_virtual": any(tok in low for tok in _VIRTUAL_MIC_TOKENS),
                        }
                    )
    except Exception:
        pass
    return devices


def _resolve_wavein_device_index(preferred_name: str = "") -> int | None:
    devices = list_input_devices()
    if not devices:
        return None
    pref = str(preferred_name or "").strip().lower()
    if pref:
        for dev in devices:
            if dev["name"].lower() == pref:
                return dev["index"]
        for dev in devices:
            if pref in dev["name"].lower():
                return dev["index"]
    for dev in devices:
        if not dev["is_virtual"]:
            return dev["index"]
    return devices[0]["index"]


class VoiceRecorderError(RuntimeError):
    """Typed error raised when audio capture cannot start or complete."""

    def __init__(self, message: str, code: str = "recorder_error"):
        super().__init__(message)
        self.code = code


def _get_winmm():
    if sys.platform != "win32":
        return None
    windll = getattr(ctypes, "windll", None)
    return getattr(windll, "winmm", None) if windll is not None else None


def _mci_call(command: str) -> None:
    """Executes one MCI command on winmm.dll and raises VoiceRecorderError on failure."""
    winmm = _get_winmm()
    if winmm is None:
        raise VoiceRecorderError(
            "Voice recording via winmm is supported only on Windows",
            code="unsupported_platform",
        )
    buf = ctypes.create_unicode_buffer(512)
    err = int(winmm.mciSendStringW(command, buf, len(buf), 0))
    if err != 0:
        err_buf = ctypes.create_unicode_buffer(512)
        winmm.mciGetErrorStringW(err, err_buf, len(err_buf))
        detail = err_buf.value.strip() or f"MCI error {err}"
        raise VoiceRecorderError(detail, code="mci_error")


def _cleanup_path(path: str | None) -> None:
    if path:
        try:
            os.remove(path)
        except OSError:
            pass


class VoiceRecorder:
    """Thread-safe 16 kHz mono 16-bit PCM WAV recorder using a dedicated MCI owner thread.

    MCI aliases in Windows are bound to the thread that opened them; routing open,
    record, stop, save, and close through one worker thread makes pywebview
    and timer calls safe.
    """

    def __init__(self, max_duration_sec: float = DEFAULT_MAX_DURATION_SEC):
        self.default_max_duration_sec = max(1.0, float(max_duration_sec))
        self._state_lock = threading.Lock()
        self._cmd_queue: queue.Queue = queue.Queue()
        self._worker: threading.Thread | None = None
        self._recording = False
        self._started_at = 0.0
        self._buffered_wav: bytes | None = None

    def is_recording(self) -> bool:
        with self._state_lock:
            return self._recording

    def elapsed_seconds(self) -> float:
        with self._state_lock:
            if not self._recording or not self._started_at:
                return 0.0
            return max(0.0, time.monotonic() - self._started_at)

    def start(self, max_duration_sec: float | None = None, preferred_device: str = "") -> None:
        """Starts recording from the preferred or best non-virtual microphone."""
        limit = max(1.0, float(max_duration_sec or self.default_max_duration_sec))
        if sys.platform == "darwin":
            self._start_darwin(limit)
            return
        if _get_winmm() is None:
            raise VoiceRecorderError(
                "Voice recording via winmm is supported only on Windows",
                code="unsupported_platform",
            )
        with self._state_lock:
            if self._recording:
                raise VoiceRecorderError("Recording is already active", code="already_recording")
            self._buffered_wav = None
            self._ensure_worker_locked()

        reply_q: queue.Queue = queue.Queue(maxsize=1)
        self._cmd_queue.put(("start", (limit, str(preferred_device or "")), reply_q))
        ok, payload = reply_q.get(timeout=5.0)
        if not ok:
            raise payload

    def _start_darwin(self, limit: float) -> None:
        avf, foundation = _get_darwin_avfoundation()
        if avf is None or foundation is None:
            raise VoiceRecorderError(
                "Microphone capture on macOS requires AVFoundation permission",
                code="unsupported_platform",
            )
        with self._state_lock:
            if self._recording:
                raise VoiceRecorderError("Recording is already active", code="already_recording")
            self._buffered_wav = None
            media_type = getattr(avf, "AVMediaTypeAudio", "soun")
            try:
                auth_fn = getattr(avf.AVCaptureDevice, "authorizationStatusForMediaType_", None)
                if auth_fn and int(auth_fn(media_type)) in (1, 2):
                    raise VoiceRecorderError("Microphone access denied in macOS System Settings", code="mic_denied")
            except VoiceRecorderError:
                raise
            except Exception:
                pass
            fd, tmp_wav = tempfile.mkstemp(prefix="markday_mac_voice_", suffix=".wav")
            os.close(fd)
            url = foundation.NSURL.fileURLWithPath_(tmp_wav)
            settings = {
                getattr(avf, "AVFormatIDKey", "AVFormatIDKey"): 1819304813,
                getattr(avf, "AVSampleRateKey", "AVSampleRateKey"): 16000.0,
                getattr(avf, "AVNumberOfChannelsKey", "AVNumberOfChannelsKey"): 1,
                getattr(avf, "AVLinearPCMBitDepthKey", "AVLinearPCMBitDepthKey"): 16,
                getattr(avf, "AVLinearPCMIsFloatKey", "AVLinearPCMIsFloatKey"): False,
                getattr(avf, "AVLinearPCMIsBigEndianKey", "AVLinearPCMIsBigEndianKey"): False,
            }
            rec, err = avf.AVAudioRecorder.alloc().initWithURL_settings_error_(url, settings, None)
            if rec is None or not rec.prepareToRecord() or not rec.recordForDuration_(float(limit)):
                _cleanup_path(tmp_wav)
                raise VoiceRecorderError(f"Could not start macOS microphone: {err or 'denied'}", code="mci_error")
            self._darwin_rec = rec
            self._darwin_path = tmp_wav
            self._recording = True
            self._started_at = time.monotonic()

    def stop(self) -> bytes:
        """Stops recording (or returns capped buffer) and returns WAV bytes."""
        if sys.platform == "darwin":
            with self._state_lock:
                was_recording = bool(self._recording)
                rec = getattr(self, "_darwin_rec", None)
                path = getattr(self, "_darwin_path", None)
                self._darwin_rec = None
                self._darwin_path = None
                self._recording = False
                self._started_at = 0.0
            if not was_recording and rec is None and not path:
                raise VoiceRecorderError("No active recording to stop", code="not_recording")
            try:
                if rec is not None and rec.isRecording():
                    rec.stop()
                if path and os.path.isfile(path):
                    with open(path, "rb") as fh:
                        data = fh.read()
                    if len(data) >= MIN_AUDIO_BYTES:
                        return data
                raise VoiceRecorderError("Captured audio is empty", code="empty_audio")
            finally:
                _cleanup_path(path)
        with self._state_lock:
            buffered = self._buffered_wav
            if buffered is not None and not self._recording:
                self._buffered_wav = None
                return buffered
            if not self._recording or self._worker is None:
                raise VoiceRecorderError("No active recording to stop", code="not_recording")

        reply_q: queue.Queue = queue.Queue(maxsize=1)
        self._cmd_queue.put(("stop", None, reply_q))
        ok, payload = reply_q.get(timeout=10.0)
        if not ok:
            raise payload
        return payload

    def cancel(self) -> None:
        """Aborts recording if active and deletes any temporary audio file."""
        if sys.platform == "darwin":
            with self._state_lock:
                rec = getattr(self, "_darwin_rec", None)
                path = getattr(self, "_darwin_path", None)
                self._darwin_rec = None
                self._darwin_path = None
                self._recording = False
                self._started_at = 0.0
            try:
                if rec is not None and rec.isRecording():
                    rec.stop()
            finally:
                _cleanup_path(path)
            return
        with self._state_lock:
            self._buffered_wav = None
            if not self._recording or self._worker is None:
                return

        reply_q: queue.Queue = queue.Queue(maxsize=1)
        self._cmd_queue.put(("cancel", None, reply_q))
        reply_q.get(timeout=5.0)

    def _ensure_worker_locked(self) -> threading.Thread:
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(
                target=self._worker_loop,
                name="markday-voice-mci",
                daemon=True,
            )
            self._worker.start()
        return self._worker

    def _worker_loop(self) -> None:
        alias: str | None = None
        tmp_path: str | None = None
        wave_handle = None
        wave_bufs: list[tuple] = []
        deadline = 0.0

        def _has_wavein(winmm_mod) -> bool:
            return bool(winmm_mod and hasattr(winmm_mod, "waveInOpen") and hasattr(winmm_mod, "waveInStop"))

        def _teardown_wavein(save_audio: bool) -> bytes:
            nonlocal wave_handle, wave_bufs, deadline
            winmm = _get_winmm()
            pcm_chunks = []
            try:
                if wave_handle and winmm:
                    try:
                        winmm.waveInStop(wave_handle)
                    except Exception:
                        pass
                    try:
                        winmm.waveInReset(wave_handle)
                    except Exception:
                        pass
                    for hdr, buf in wave_bufs:
                        try:
                            winmm.waveInUnprepareHeader(wave_handle, ctypes.byref(hdr), ctypes.sizeof(hdr))
                        except Exception:
                            pass
                        recorded = int(getattr(hdr, "dwBytesRecorded", 0) or 0)
                        if save_audio and recorded > 0:
                            pcm_chunks.append(buf.raw[:recorded])
                    try:
                        winmm.waveInClose(wave_handle)
                    except Exception:
                        pass
            finally:
                wave_handle = None
                wave_bufs = []
                deadline = 0.0
                with self._state_lock:
                    self._recording = False
                    self._started_at = 0.0

            if not save_audio or not pcm_chunks:
                return b""
            out = io.BytesIO()
            with wave.open(out, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(16000)
                wf.writeframes(b"".join(pcm_chunks))
            return out.getvalue()

        def _teardown(save_audio: bool) -> bytes:
            nonlocal alias, tmp_path, deadline
            if wave_handle is not None:
                return _teardown_wavein(save_audio)
            data = b""
            try:
                if alias:
                    try:
                        _mci_call(f"stop {alias} wait")
                    except VoiceRecorderError:
                        pass
                    if save_audio and tmp_path:
                        _mci_call(f'save {alias} "{tmp_path}" wait')
                        if os.path.exists(tmp_path):
                            with open(tmp_path, "rb") as fh:
                                data = fh.read()
            finally:
                if alias:
                    try:
                        _mci_call(f"close {alias} wait")
                    except VoiceRecorderError:
                        pass
                _cleanup_path(tmp_path)
                alias = None
                tmp_path = None
                deadline = 0.0
                with self._state_lock:
                    self._recording = False
                    self._started_at = 0.0
            return data

        while True:
            is_active = bool(alias or wave_handle)
            timeout = 0.15 if is_active else None
            try:
                cmd, arg, reply_q = self._cmd_queue.get(timeout=timeout)
            except queue.Empty:
                if is_active and deadline and time.monotonic() >= deadline:
                    try:
                        wav_bytes = _teardown(save_audio=True)
                        if len(wav_bytes) >= MIN_AUDIO_BYTES:
                            with self._state_lock:
                                self._buffered_wav = wav_bytes
                    except Exception:
                        _teardown(save_audio=False)
                continue

            if cmd == "start":
                if is_active:
                    reply_q.put((False, VoiceRecorderError("Recording already active", code="already_recording")))
                    continue
                limit_val, pref_name = arg if isinstance(arg, tuple) else (float(arg), "")
                winmm = _get_winmm()
                dev_idx = _resolve_wavein_device_index(pref_name) if _has_wavein(winmm) else None
                if dev_idx is not None and _has_wavein(winmm):
                    try:
                        wfx = _WAVEFORMATEX(1, 1, 16000, 32000, 2, 16, 0)
                        h_wi = ctypes.c_void_p()
                        err = int(winmm.waveInOpen(ctypes.byref(h_wi), int(dev_idx), ctypes.byref(wfx), 0, 0, 0))
                        if err != 0:
                            raise VoiceRecorderError(f"waveInOpen failed ({err})", code="mci_error")
                        wave_handle = h_wi
                        chunk_bytes = 32000 * int(min(35, max(2, round(limit_val) + 1)))
                        buf = ctypes.create_string_buffer(chunk_bytes)
                        hdr = _WAVEHDR()
                        hdr.lpData = ctypes.cast(buf, ctypes.c_char_p)
                        hdr.dwBufferLength = chunk_bytes
                        err_p = int(winmm.waveInPrepareHeader(wave_handle, ctypes.byref(hdr), ctypes.sizeof(hdr)))
                        err_a = int(winmm.waveInAddBuffer(wave_handle, ctypes.byref(hdr), ctypes.sizeof(hdr))) if err_p == 0 else err_p
                        err_s = int(winmm.waveInStart(wave_handle)) if err_a == 0 else err_a
                        wave_bufs = [(hdr, buf)]
                        if err_s != 0:
                            raise VoiceRecorderError(f"waveInStart failed ({err_s})", code="mci_error")
                        now = time.monotonic()
                        deadline = now + float(limit_val)
                        with self._state_lock:
                            self._recording = True
                            self._started_at = now
                        reply_q.put((True, None))
                        continue
                    except Exception as exc:
                        _teardown_wavein(save_audio=False)
                        reply_q.put((False, exc if isinstance(exc, VoiceRecorderError) else VoiceRecorderError(str(exc), code="mci_error")))
                        continue

                new_alias = f"mdv_{uuid.uuid4().hex[:10]}"
                fd, path = tempfile.mkstemp(prefix="markday_voice_", suffix=".wav")
                os.close(fd)
                try:
                    _mci_call(f"open new Type waveaudio alias {new_alias} wait")
                    _mci_call(
                        f"set {new_alias} time format ms bitspersample 16 "
                        f"channels 1 samplespersec 16000 alignment 2 bytespersec 32000 format tag pcm wait"
                    )
                    _mci_call(f"record {new_alias}")
                    alias = new_alias
                    tmp_path = path
                    now = time.monotonic()
                    deadline = now + float(limit_val)
                    with self._state_lock:
                        self._recording = True
                        self._started_at = now
                    reply_q.put((True, None))
                except Exception as exc:
                    alias = new_alias
                    tmp_path = path
                    _teardown(save_audio=False)
                    if isinstance(exc, VoiceRecorderError):
                        reply_q.put((False, exc))
                    else:
                        reply_q.put((False, VoiceRecorderError(str(exc), code="mci_error")))

            elif cmd == "stop":
                try:
                    wav_bytes = _teardown(save_audio=True)
                    if len(wav_bytes) < MIN_AUDIO_BYTES:
                        reply_q.put((False, VoiceRecorderError("Captured audio is empty", code="empty_audio")))
                    else:
                        reply_q.put((True, wav_bytes))
                except Exception as exc:
                    _teardown(save_audio=False)
                    if isinstance(exc, VoiceRecorderError):
                        reply_q.put((False, exc))
                    else:
                        reply_q.put((False, VoiceRecorderError(str(exc), code="mci_error")))

            elif cmd == "cancel":
                _teardown(save_audio=False)
                reply_q.put((True, None))
