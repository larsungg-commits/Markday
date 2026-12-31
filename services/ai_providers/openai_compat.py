"""OpenAI-compatible REST provider (OpenAI, Groq Whisper/LLM, OpenRouter, Ollama)."""
from __future__ import annotations

from typing import Any, Callable

from services import http_transport
from services.ai_providers.base import BaseAIProvider, ProviderError, parse_json_text, redact_secret
from services.secrets import get_secret
from services.storage import get_config


class OpenAICompatProvider(BaseAIProvider):
    """Lightweight OpenAI-compatible client over shared httpx transport (zero external SDKs)."""

    name = "openai_compat"

    def __init__(
        self,
        *,
        base_url: str = "",
        secret_key: str = "openai_api_key",
        default_model: str = "gpt-4o-mini",
        stt_model: str = "whisper-1",
        get_config_fn: Callable[[], dict] | None = None,
        get_key_fn: Callable[[], str] | None = None,
        getproxies_fn: Callable[[], dict] | None = None,
        client_cls=None,
    ):
        self.base_url = str(base_url or "").rstrip("/")
        self.secret_key = secret_key
        self.default_model = default_model
        self.stt_model = stt_model
        self._get_config_fn = get_config_fn
        self._get_key_fn = get_key_fn
        self._getproxies_fn = getproxies_fn
        self._client_cls = client_cls

    def _resolve_base_url(self) -> str:
        cfg = (self._get_config_fn or get_config)() or {}
        url = self.base_url or str(cfg.get("ai_base_url") or "https://api.openai.com/v1").rstrip("/")
        return url

    def _resolve_key(self, api_key: str = "") -> str:
        if api_key.strip():
            return api_key.strip()
        if self._get_key_fn:
            val = self._get_key_fn()
        else:
            val = get_secret(self.secret_key)
        if not val and not self._is_local_url():
            raise ProviderError(f"API key '{self.secret_key}' is not configured", code="missing_key")
        return val or "ollama"

    def _is_local_url(self) -> bool:
        base = self._resolve_base_url().lower()
        return base.startswith(("http://127.0.0.1", "http://localhost"))

    def _headers(self, key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {key}"} if key else {}

    def _handle_error_resp(self, resp) -> None:
        detail = redact_secret(getattr(resp, "text", "")[:300])
        try:
            err = resp.json().get("error")
            if isinstance(err, dict) and err.get("message"):
                detail = redact_secret(str(err["message"]))
        except Exception:
            pass
        if resp.status_code in (401, 403):
            raise ProviderError(detail or "Unauthorized API key", code="invalid_key", status_code=resp.status_code)
        if resp.status_code == 404:
            raise ProviderError(detail or "Model or endpoint not found", code="model_not_found", status_code=404)
        if resp.status_code == 429:
            raise ProviderError(detail or "Rate limit exceeded", code="rate_limit", status_code=429)
        raise ProviderError(detail or f"API returned HTTP {resp.status_code}", code="api_error", status_code=resp.status_code)

    def test_connection(self, api_key: str = "", model: str = "", explicit_proxy: str | None = None, timeout: float = 15.0) -> dict:
        target_model = (model or self.default_model).strip()
        try:
            key = self._resolve_key(api_key)
            resp, mode = http_transport.request_with_fallback(
                "GET",
                f"{self._resolve_base_url()}/models",
                headers=self._headers(key),
                timeout=timeout,
                explicit_proxy=explicit_proxy,
                get_config_fn=self._get_config_fn or get_config,
                getproxies_fn=self._getproxies_fn,
                client_cls=self._client_cls,
            )
            if resp.status_code != 200:
                self._handle_error_resp(resp)
            items = resp.json().get("data") or []
            ids = [str(m.get("id")) for m in items if isinstance(m, dict) and m.get("id")]
            return {
                "status": "ok" if (not ids or target_model in ids) else "warning",
                "model": target_model,
                "model_available": (not ids or target_model in ids),
                "available_count": len(ids),
                "transport": mode,
            }
        except (ProviderError, http_transport.TransportError) as exc:
            return {"status": "error", "code": getattr(exc, "code", "network_error"), "message": str(exc), "model": target_model}

    def transcribe_audio(
        self,
        audio_wav_bytes: bytes,
        *,
        language: str = "",
        api_key: str = "",
        model: str = "",
        timeout: float = 20.0,
        explicit_proxy: str | None = None,
    ) -> str:
        key = self._resolve_key(api_key)
        stt_model = (model or self.stt_model).strip()
        form_data = {"model": stt_model}
        if language in ("ru", "en"):
            form_data["language"] = language
        try:
            resp, _ = http_transport.request_with_fallback(
                "POST",
                f"{self._resolve_base_url()}/audio/transcriptions",
                headers=self._headers(key),
                data=form_data,
                files={"file": ("voice.wav", audio_wav_bytes, "audio/wav")},
                timeout=timeout,
                explicit_proxy=explicit_proxy,
                get_config_fn=self._get_config_fn or get_config,
                getproxies_fn=self._getproxies_fn,
                client_cls=self._client_cls,
            )
        except http_transport.TransportError as exc:
            raise ProviderError(str(exc), code=exc.code) from exc

        if resp.status_code != 200:
            self._handle_error_resp(resp)
        try:
            return str(resp.json().get("text") or "").strip()
        except ValueError as exc:
            raise ProviderError(f"Invalid transcription JSON: {exc}", code="invalid_response") from exc

    def generate_json(
        self,
        prompt: str,
        *,
        audio_wav_bytes: bytes | None = None,
        schema: dict | None = None,
        system_instruction: str = "",
        api_key: str = "",
        model: str = "",
        temperature: float = 0.1,
        timeout: float = 30.0,
        explicit_proxy: str | None = None,
    ) -> dict[str, Any]:
        key = self._resolve_key(api_key)
        target_model = (model or self.default_model).strip()

        eff_prompt = str(prompt)
        transcript_hint = ""
        if audio_wav_bytes:
            transcript_hint = self.transcribe_audio(
                audio_wav_bytes,
                api_key=key,
                timeout=min(timeout, 20.0),
                explicit_proxy=explicit_proxy,
            )
            eff_prompt = f"{eff_prompt}\nTranscribed speech: {transcript_hint}"

        messages = []
        if system_instruction:
            messages.append({"role": "system", "content": str(system_instruction)})
        messages.append({"role": "user", "content": eff_prompt})

        body = {
            "model": target_model,
            "messages": messages,
            "temperature": float(temperature),
            "response_format": {"type": "json_object"},
        }
        try:
            resp, mode = http_transport.request_with_fallback(
                "POST",
                f"{self._resolve_base_url()}/chat/completions",
                headers=self._headers(key),
                json_body=body,
                timeout=timeout,
                explicit_proxy=explicit_proxy,
                get_config_fn=self._get_config_fn or get_config,
                getproxies_fn=self._getproxies_fn,
                client_cls=self._client_cls,
            )
        except http_transport.TransportError as exc:
            raise ProviderError(str(exc), code=exc.code) from exc

        if resp.status_code != 200:
            self._handle_error_resp(resp)
        try:
            payload = resp.json()
            raw_content = payload["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"Invalid chat completion payload: {exc}", code="invalid_response") from exc

        parsed = parse_json_text(raw_content)
        if isinstance(parsed, dict) and transcript_hint and not parsed.get("transcript"):
            parsed["transcript"] = transcript_hint
        return {
            "data": parsed,
            "model": target_model,
            "provider": self.name,
            "transport": mode,
            "usage": payload.get("usage") or {},
        }
