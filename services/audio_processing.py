"""Pure-stdlib PCM WAV diagnostics, F9 click trim, silence trimming, and loudness normalization."""
from __future__ import annotations

from array import array
import io
import math
import sys
import wave


def _downmix_mono_16(samples: array, channels: int) -> array:
    if channels <= 1:
        return samples
    out = array("h")
    total = len(samples) - (len(samples) % channels)
    for i in range(0, total, channels):
        acc = sum(samples[i : i + channels])
        out.append(int(acc / channels))
    return out


def trim_and_normalize_wav(
    wav_bytes: bytes,
    *,
    skip_start_ms: int = 80,
    silence_threshold: int = 240,
    pad_ms: int = 120,
    target_peak_ratio: float = 0.80,
    min_peak_audible: int = 90,
) -> tuple[bytes, dict]:
    """Analyzes WAV PCM levels, trims dead silence/F9 click, and normalizes quiet speech.

    Returns (processed_wav_bytes, stats_dict). Never fails silently on valid PCM; falls
    back cleanly if input is not a standard 16-bit PCM WAV (e.g. compressed/synthetic bytes).
    """
    if not wav_bytes or len(wav_bytes) < 64:
        return wav_bytes, {"is_silent": True, "is_too_quiet": True, "raw_peak": 0, "rms": 0.0, "duration_sec": 0.0}

    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            framerate = wf.getframerate()
            nframes = wf.getnframes()
            raw_frames = wf.readframes(nframes)
    except wave.Error:
        return wav_bytes, {"is_silent": False, "is_too_quiet": False, "raw_peak": 1000, "rms": 200.0, "duration_sec": 0.0}

    if nframes <= 0 or framerate <= 0 or sampwidth != 2:
        return wav_bytes, {"is_silent": nframes <= 0, "is_too_quiet": nframes <= 0, "raw_peak": 0, "rms": 0.0, "duration_sec": 0.0}

    pcm = array("h")
    pcm.frombytes(raw_frames)
    if sys.byteorder == "big":
        pcm.byteswap()
    pcm = _downmix_mono_16(pcm, channels)

    total_samples = len(pcm)
    duration_sec = round(total_samples / float(framerate), 2)
    if total_samples == 0:
        return wav_bytes, {"is_silent": True, "is_too_quiet": True, "raw_peak": 0, "rms": 0.0, "duration_sec": 0.0}

    raw_peak = max(abs(x) for x in pcm)
    mean_sq = sum(x * x for x in pcm) / float(total_samples)
    rms = round(math.sqrt(mean_sq), 1)
    is_silent = raw_peak == 0
    is_too_quiet = raw_peak < min_peak_audible

    if is_silent or is_too_quiet:
        return wav_bytes, {
            "is_silent": is_silent,
            "is_too_quiet": is_too_quiet,
            "raw_peak": raw_peak,
            "rms": rms,
            "duration_sec": duration_sec,
            "trimmed_duration_sec": duration_sec,
            "gain_applied": 1.0,
        }

    # Skip initial F9 mechanical keypress transient only when clip is long enough
    start_offset = int((skip_start_ms / 1000.0) * framerate) if total_samples > int(0.45 * framerate) else 0
    active = pcm[start_offset:] if start_offset < total_samples else pcm

    # Trim leading & trailing silence while preserving breathing room padding
    gate = max(int(silence_threshold), int(raw_peak * 0.04))
    chunk = max(1, int(0.02 * framerate))  # 20ms analysis windows
    n_act = len(active)
    first_idx = 0
    last_idx = n_act

    for i in range(0, n_act, chunk):
        win = active[i : i + chunk]
        if win and max(abs(v) for v in win) >= gate:
            first_idx = max(0, i - int((pad_ms / 1000.0) * framerate))
            break
    else:
        first_idx = 0

    for i in range(n_act - chunk, -1, -chunk):
        win = active[max(0, i) : i + chunk]
        if win and max(abs(v) for v in win) >= gate:
            last_idx = min(n_act, i + chunk + int((pad_ms / 1000.0) * framerate))
            break

    min_keep = int(0.25 * framerate)
    trimmed = active[first_idx:last_idx] if (last_idx - first_idx) >= min_keep else active

    # Normalize quiet microphones smoothly without boosting empty hiss excessively
    trimmed_peak = max((abs(v) for v in trimmed), default=raw_peak)
    target_peak = int(32767 * target_peak_ratio)
    gain = 1.0
    if 0 < trimmed_peak < int(target_peak * 0.78):
        gain = min(14.0, target_peak / float(trimmed_peak))

    if gain > 1.05:
        out_samples = array("h", (max(-32768, min(32767, int(round(v * gain)))) for v in trimmed))
    else:
        out_samples = trimmed

    if sys.byteorder == "big":
        out_samples.byteswap()
    out_buf = io.BytesIO()
    with wave.open(out_buf, "wb") as wf_out:
        wf_out.setnchannels(1)
        wf_out.setsampwidth(2)
        wf_out.setframerate(framerate)
        wf_out.writeframes(out_samples.tobytes())

    out_bytes = out_buf.getvalue()
    trimmed_dur = round(len(trimmed) / float(framerate), 2)
    return out_bytes, {
        "is_silent": False,
        "is_too_quiet": False,
        "raw_peak": raw_peak,
        "rms": rms,
        "duration_sec": duration_sec,
        "trimmed_duration_sec": trimmed_dur,
        "gain_applied": round(gain, 2),
    }
