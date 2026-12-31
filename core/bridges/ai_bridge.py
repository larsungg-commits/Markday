"""Voice & Text AI Assistant Bridge (core/bridges/ai_bridge.py)."""
from __future__ import annotations

import base64
import binascii
import sys

from core import ai_assistant, ai_executor
from core.bridges.base import BaseBridge
from services import gemini_client, settings_service
from services.voice_recorder import VoiceRecorder, VoiceRecorderError, list_input_devices


_MAX_AUDIO_UPLOAD_BYTES = 12 * 1024 * 1024


def _localize_recorder_error(exc: VoiceRecorderError, lang: str) -> str:
    is_en = lang == "en"
    code = getattr(exc, "code", "recorder_error")
    if code == "unsupported_platform":
        return (
            "Microphone capture is unavailable on this platform"
            if is_en
            else "Запись с микрофона недоступна на этой платформе"
        )
    if code == "mic_denied":
        return (
            "Microphone access denied. Enable Markday in System Settings -> Privacy & Security -> Microphone"
            if is_en
            else "Нет доступа к микрофону. Разрешите Markday в Системных настройках -> Конфиденциальность и безопасность -> Микрофон"
        )
    if code == "already_recording":
        return "Recording is already active" if is_en else "Запись уже идёт"
    if code == "not_recording":
        return "No active recording" if is_en else "Запись не запущена"
    if code == "empty_audio":
        return "No audio captured from microphone" if is_en else "Микрофон не передал аудиосигнал"
    return f"Microphone error: {exc}" if is_en else f"Ошибка микрофона: {exc}"


class AIBridge(BaseBridge):
    """Bridge mixin exposing Voice/Text AI capture, planning, confirmation, and Undo."""

    def __init__(self):
        super().__init__()
        self._voice_recorder = VoiceRecorder()

    def _recorder(self) -> VoiceRecorder:
        rec = getattr(self, "_voice_recorder", None)
        if rec is None:
            rec = VoiceRecorder()
            self._voice_recorder = rec
        return rec

    def _ui_lang(self, override: str = "") -> str:
        raw = str(override or "").strip().lower()
        if raw in ("ru", "en"):
            return raw
        cfg_lang = str(settings_service.get_settings().get("language") or "ru").lower()
        return cfg_lang if cfg_lang in ("ru", "en") else "ru"

    def get_ai_status(self) -> dict:
        """Returns local AI configuration, audio devices, and recorder state without network calls."""
        cfg = settings_service.get_settings()
        rec = self._recorder()
        return {
            "status": "ok",
            "has_key": bool(cfg.get("has_gemini_key")),
            "model": cfg.get("gemini_model") or gemini_client.DEFAULT_GEMINI_MODEL,
            "recommended_models": list(gemini_client.RECOMMENDED_GEMINI_MODELS),
            "ai_mic_label": cfg.get("ai_mic_label", ""),
            "ai_vad_enabled": bool(cfg.get("ai_vad_enabled", True)),
            "input_devices": list_input_devices(),
            "is_recording": rec.is_recording(),
            "elapsed_seconds": round(rec.elapsed_seconds(), 1),
            "max_duration_sec": rec.default_max_duration_sec,
            "mic_supported": True,
        }

    def test_ai_connection(self, api_key: str = "", model: str = "") -> dict:
        """Tests Gemini API connectivity and model availability without holding app lock."""
        return gemini_client.test_connection(api_key=api_key, model=model)

    def start_voice_recording(self, preferred_mic: str = "") -> dict:
        """Starts fallback Python 16 kHz mono WAV microphone recording."""
        rec = self._recorder()
        lang = self._ui_lang()
        pref = str(preferred_mic or "").strip() or str(settings_service.get_settings().get("ai_mic_label") or "").strip()
        try:
            rec.start(preferred_device=pref)
            return {"status": "recording", "max_duration_sec": rec.default_max_duration_sec}
        except TypeError:
            # Backward-compatible signature if a mock overrides rec.start() without kwargs
            try:
                rec.start()
                return {"status": "recording", "max_duration_sec": rec.default_max_duration_sec}
            except VoiceRecorderError as exc:
                return {"status": "error", "code": exc.code, "message": _localize_recorder_error(exc, lang)}
        except VoiceRecorderError as exc:
            return {"status": "error", "code": exc.code, "message": _localize_recorder_error(exc, lang)}

    def cancel_voice_recording(self) -> dict:
        """Aborts active microphone capture and deletes temporary audio."""
        self._recorder().cancel()
        return {"status": "ok"}

    def stop_voice_and_plan(self, language: str = "") -> dict:
        """Stops Python fallback recording and asks Gemini to build a preview plan."""
        lang = self._ui_lang(language)
        rec = self._recorder()
        try:
            wav_bytes = rec.stop()
        except VoiceRecorderError as exc:
            return {"status": "error", "code": exc.code, "message": _localize_recorder_error(exc, lang)}

        with self.lock:
            snapshot = ai_executor.build_live_context()

        return ai_assistant.plan_from_input(
            audio_wav_bytes=wav_bytes,
            language=lang,
            snapshot=snapshot,
        )

    def plan_ai_audio_wav(self, wav_base64: str, language: str = "") -> dict:
        """Plans actions from browser/WebView Web Audio PCM WAV (base64)."""
        lang = self._ui_lang(language)
        raw_b64 = str(wav_base64 or "").strip()
        if "," in raw_b64 and raw_b64.startswith("data:"):
            raw_b64 = raw_b64.split(",", 1)[1]
        try:
            wav_bytes = base64.b64decode(raw_b64, validate=True)
        except (ValueError, binascii.Error):
            return {"status": "error", "code": "invalid_audio", "message": "Invalid audio payload" if lang == "en" else "Некорректные аудиоданные"}
        if len(wav_bytes) > _MAX_AUDIO_UPLOAD_BYTES:
            return {"status": "error", "code": "audio_too_large", "message": "Audio clip is too large" if lang == "en" else "Аудиозапись слишком большая"}

        with self.lock:
            snapshot = ai_executor.build_live_context()

        return ai_assistant.plan_from_input(
            audio_wav_bytes=wav_bytes,
            language=lang,
            snapshot=snapshot,
        )

    def plan_ai_text(self, text: str, language: str = "") -> dict:
        """Builds a preview plan from typed/corrected text without modifying Markday stores."""
        lang = self._ui_lang(language)
        with self.lock:
            snapshot = ai_executor.build_live_context()

        return ai_assistant.plan_from_input(
            text=text,
            language=lang,
            snapshot=snapshot,
        )

    def confirm_ai_actions(self, plan_id: str, selected_action_ids=None) -> dict:
        """Executes confirmed actions under AppBridge lock and returns refresh targets + undo_id."""
        with self.lock:
            return ai_assistant.confirm_plan(plan_id, selected_action_ids=selected_action_ids)

    def undo_ai_actions(self, undo_id: str) -> dict:
        """Reverts previously applied AI actions cleanly under AppBridge lock."""
        with self.lock:
            return ai_assistant.undo_plan_execution(undo_id)

    def reject_ai_plan(self, plan_id: str) -> dict:
        """Discards a pending AI plan cleanly."""
        return ai_assistant.reject_plan(plan_id)
