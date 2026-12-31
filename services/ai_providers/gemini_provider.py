"""Google Gemini REST provider built over Markday shared keep-alive transport."""
from __future__ import annotations

import base64
import time
from typing import Any, Callable

from services import http_transport
from services.ai_providers.base import BaseAIProvider, ProviderError, parse_json_text, redact_secret
from services.secrets import get_gemini_api_key
from services.storage import get_config


GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
RECOMMENDED_GEMINI_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-3.5-flash",
)


def _extract_error_message(resp) -> str:
    try:
        payload = resp.json()
        err = payload.get("error") if isinstance(payload, dict) else None
        if isinstance(err, dict) and err.get("message"):
            return redact_secret(str(err["message"]))
    except Exception:
        pass
    return redact_secret(getattr(resp, "text", "")[:300])


def _default_thinking_config(model: str) -> dict | None:
    low = model.lower()
    if any(tok in low for tok in ("tts", "image", "transcribe")):
        return None
    if any(tok in low for tok in ("gemini-3.5", "gemini-3.6", "gemini-3.7", "gemini-3.8", "flash-lite-latest", "flash-latest")):
        return {"thinkingLevel": "MINIMAL"}
    if any(tok in low for tok in ("gemini-2.5", "gemini-3.1", "gemini-3-")):
        return {"thinkingBudget": 0}
    return None


def _extract_candidate_json(payload: dict) -> dict | list:
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ProviderError("Gemini response contained no candidates", code="invalid_response")

    parts = (candidates[0].get("content") or {}).get("parts") or []
    chunks = [
        p["text"]
        for p in parts
        if isinstance(p, dict) and not p.get("thought") and isinstance(p.get("text"), str)
    ]
    raw_text = "".join(chunks).strip()
    if not raw_text:
        raise ProviderError("Gemini response contained no text output", code="invalid_response")
    return parse_json_text(raw_text)


class GeminiProvider(BaseAIProvider):
    """Gemini REST provider with keep-alive pooling and minimal-thinking tuning."""

    name = "gemini"

    def __init__(
        self,
        *,
        get_config_fn: Callable[[], dict] | None = None,
        get_key_fn: Callable[[], str] | None = None,
        getproxies_fn: Callable[[], dict] | None = None,
        client_cls=None,
    ):
        self._get_config_fn = get_config_fn
        self._get_key_fn = get_key_fn
        self._getproxies_fn = getproxies_fn
        self._client_cls = client_cls

    def _resolve_key(self, api_key: str = "") -> str:
        fn = self._get_key_fn or get_gemini_api_key
        resolved = str(api_key or "").strip() or fn()
        if not resolved:
            raise ProviderError("Gemini API key is not configured", code="missing_key")
        return resolved

    def _resolve_model(self, model: str = "") -> str:
        fn = self._get_config_fn or get_config
        raw = str(model or "").strip() or str((fn() or {}).get("gemini_model") or "").strip()
        if raw.startswith("models/"):
            raw = raw[len("models/"):]
        return raw or DEFAULT_GEMINI_MODEL

    def _request(
        self,
        method: str,
        url: str,
        api_key: str,
        *,
        json_body: dict | None = None,
        params: dict | None = None,
        timeout: float = 25.0,
        explicit_proxy: str | None = None,
    ) -> tuple[dict, str]:
        try:
            resp, mode = http_transport.request_with_fallback(
                method,
                url,
                headers={"x-goog-api-key": api_key},
                json_body=json_body,
                params=params,
                timeout=timeout,
                explicit_proxy=explicit_proxy,
                get_config_fn=self._get_config_fn or get_config,
                getproxies_fn=self._getproxies_fn,
                client_cls=self._client_cls,
            )
        except http_transport.TransportError as exc:
            raise ProviderError(str(exc), code=exc.code) from exc

        if resp.status_code == 200:
            try:
                return resp.json(), mode
            except ValueError as exc:
                raise ProviderError(f"Invalid JSON from Gemini endpoint: {exc}", code="invalid_response", status_code=200) from exc

        detail = _extract_error_message(resp)
        if resp.status_code in (401, 403):
            raise ProviderError(detail or "Invalid or unauthorized Gemini API key", code="invalid_key", status_code=resp.status_code)
        if resp.status_code == 400 and "api key" in detail.lower():
            raise ProviderError(detail, code="invalid_key", status_code=400)
        if resp.status_code == 404:
            raise ProviderError(detail or "Gemini model not found", code="model_not_found", status_code=404)
        if resp.status_code == 429:
            raise ProviderError(detail or "Gemini API rate limit exceeded", code="rate_limit", status_code=429)
        if resp.status_code in (500, 502, 503, 504):
            raise ProviderError(detail or f"Gemini service temporarily overloaded ({resp.status_code})", code="service_unavailable", status_code=resp.status_code)
        raise ProviderError(detail or f"Gemini API returned HTTP {resp.status_code}", code="api_error", status_code=resp.status_code)

    def list_models(self, api_key: str = "", explicit_proxy: str | None = None, timeout: float = 15.0) -> list[dict]:
        resolved_key = self._resolve_key(api_key)
        data, _ = self._request(
            "GET",
            f"{GEMINI_API_BASE}/models",
            resolved_key,
            params={"pageSize": 100},
            timeout=timeout,
            explicit_proxy=explicit_proxy,
        )
        out = []
        for item in data.get("models", []):
            if not isinstance(item, dict):
                continue
            if "generateContent" not in (item.get("supportedGenerationMethods") or []):
                continue
            name = str(item.get("name") or "").replace("models/", "")
            if name:
                out.append(
                    {
                        "id": name,
                        "display_name": str(item.get("displayName") or name),
                        "input_token_limit": item.get("inputTokenLimit"),
                        "output_token_limit": item.get("outputTokenLimit"),
                    }
                )
        return out

    def test_connection(self, api_key: str = "", model: str = "", explicit_proxy: str | None = None, timeout: float = 15.0) -> dict:
        resolved_model = self._resolve_model(model)
        try:
            models = self.list_models(api_key=api_key, explicit_proxy=explicit_proxy, timeout=timeout)
        except ProviderError as exc:
            return {"status": "error", "code": exc.code, "message": str(exc), "model": resolved_model}

        available_ids = [m["id"] for m in models]
        recommended = [m for m in RECOMMENDED_GEMINI_MODELS if m in available_ids]
        model_available = resolved_model in available_ids
        return {
            "status": "ok" if model_available else "warning",
            "model": resolved_model,
            "model_available": model_available,
            "available_count": len(available_ids),
            "recommended_models": recommended or available_ids[:5],
        }

    def _post_generate_with_retry(
        self,
        model_id: str,
        resolved_key: str,
        parts: list[dict],
        system_instruction: str,
        gen_config: dict[str, Any],
        timeout: float,
        explicit_proxy: str | None,
    ) -> tuple[dict, str]:
        endpoint = f"{GEMINI_API_BASE}/models/{model_id}:generateContent"
        eff_cfg = dict(gen_config)
        think_cfg = _default_thinking_config(model_id)
        if think_cfg:
            eff_cfg["thinkingConfig"] = think_cfg
        body: dict[str, Any] = {"contents": [{"role": "user", "parts": parts}], "generationConfig": eff_cfg}
        if system_instruction:
            body["system_instruction"] = {"parts": [{"text": str(system_instruction)}]}

        try:
            return self._request("POST", endpoint, resolved_key, json_body=body, timeout=timeout, explicit_proxy=explicit_proxy)
        except ProviderError as exc:
            if think_cfg and exc.status_code == 400 and ("thinking" in str(exc).lower() or "invalid" in str(exc).lower()):
                retry_body = dict(body, generationConfig={k: v for k, v in eff_cfg.items() if k != "thinkingConfig"})
                return self._request("POST", endpoint, resolved_key, json_body=retry_body, timeout=timeout, explicit_proxy=explicit_proxy)
            if exc.status_code == 503:
                time.sleep(0.35)
                return self._request("POST", endpoint, resolved_key, json_body=body, timeout=timeout, explicit_proxy=explicit_proxy)
            raise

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
        resolved_key = self._resolve_key(api_key)
        resolved_model = self._resolve_model(model)

        parts: list[dict] = [{"text": str(prompt)}]
        if audio_wav_bytes:
            parts.append({"inline_data": {"mime_type": "audio/wav", "data": base64.b64encode(audio_wav_bytes).decode("ascii")}})

        base_gen_config: dict[str, Any] = {
            "temperature": float(temperature),
            "responseMimeType": "application/json",
        }
        if schema:
            base_gen_config["responseSchema"] = schema

        active_model = resolved_model
        try:
            payload, mode = self._post_generate_with_retry(
                active_model, resolved_key, parts, system_instruction, base_gen_config, timeout, explicit_proxy
            )
        except ProviderError as exc:
            if exc.status_code == 503 and not str(model or "").strip() and resolved_model == DEFAULT_GEMINI_MODEL:
                active_model = "gemini-3.1-flash-lite"
                payload, mode = self._post_generate_with_retry(
                    active_model, resolved_key, parts, system_instruction, base_gen_config, timeout, explicit_proxy
                )
            else:
                raise

        return {
            "data": _extract_candidate_json(payload),
            "model": active_model,
            "provider": self.name,
            "transport": mode,
            "usage": payload.get("usageMetadata") or {},
        }
