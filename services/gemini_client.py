"""Backward-compatible Gemini REST facade backed by GeminiProvider & shared http_transport."""
from __future__ import annotations

import urllib.request

import httpx

from services.ai_providers.base import ProviderError, redact_secret
from services.ai_providers.gemini_provider import (
    DEFAULT_GEMINI_MODEL,
    GEMINI_API_BASE,
    RECOMMENDED_GEMINI_MODELS,
    GeminiProvider,
)
from services.secrets import get_gemini_api_key
from services.storage import get_config


GeminiError = ProviderError


def _redact_secret(text: str) -> str:
    return redact_secret(text)


def _provider() -> GeminiProvider:
    return GeminiProvider(
        get_config_fn=lambda: get_config(),
        get_key_fn=lambda: get_gemini_api_key(),
        getproxies_fn=lambda: urllib.request.getproxies(),
        client_cls=httpx.Client,
    )


def list_models(
    api_key: str = "",
    explicit_proxy: str | None = None,
    timeout: float = 15.0,
) -> list[dict]:
    """Lists available Gemini models supporting generateContent."""
    return _provider().list_models(api_key=api_key, explicit_proxy=explicit_proxy, timeout=timeout)


def test_connection(
    api_key: str = "",
    model: str = "",
    explicit_proxy: str | None = None,
    timeout: float = 15.0,
) -> dict:
    """Checks API key validity, proxy connectivity, and model availability."""
    return _provider().test_connection(api_key=api_key, model=model, explicit_proxy=explicit_proxy, timeout=timeout)


def generate_json(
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
) -> dict:
    """Sends text + optional WAV audio to Gemini generateContent and parses JSON output."""
    return _provider().generate_json(
        prompt,
        audio_wav_bytes=audio_wav_bytes,
        schema=schema,
        system_instruction=system_instruction,
        api_key=api_key,
        model=model,
        temperature=temperature,
        timeout=timeout,
        explicit_proxy=explicit_proxy,
    )
