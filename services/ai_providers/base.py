"""Pluggable AI provider base contract and typed error handling."""
from __future__ import annotations

from abc import ABC, abstractmethod
import json
import re
from typing import Any


_SECRET_SCRUB_RE = re.compile(r"(AIza[0-9A-Za-z_-]{15,}|sk-[0-9A-Za-z_-]{12,}|gsk_[0-9A-Za-z_-]{12,})")
_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.DOTALL)


def redact_secret(text: str) -> str:
    """Replaces known provider API key patterns with [REDACTED]."""
    return _SECRET_SCRUB_RE.sub("[REDACTED]", str(text or ""))


def parse_json_text(raw_text: str) -> dict | list:
    """Strips optional Markdown code fences and parses JSON cleanly."""
    cleaned = _FENCE_RE.sub("", str(raw_text or "").strip()).strip()
    try:
        return json.loads(cleaned)
    except ValueError as exc:
        raise ProviderError(f"Model returned non-JSON text: {exc}", code="invalid_response") from exc


class ProviderError(RuntimeError):
    """Unified typed error raised by any AI/STT provider."""

    def __init__(self, message: str, code: str = "provider_error", status_code: int | None = None):
        super().__init__(redact_secret(message))
        self.code = code
        self.status_code = status_code


class BaseAIProvider(ABC):
    """Common interface for multimodal / LLM / STT backends (Gemini, OpenAI-compatible, etc.)."""

    name: str = "base"

    @abstractmethod
    def test_connection(self, api_key: str = "", model: str = "", **kwargs: Any) -> dict:
        """Checks credentials, transport, and model availability."""

    @abstractmethod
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
    ) -> dict:
        """Runs text or audio+text generation and returns parsed JSON data + metadata."""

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
        """Optional dedicated speech-to-text endpoint (used by Whisper/Groq providers)."""
        raise ProviderError(f"Dedicated STT is not implemented on provider '{self.name}'", code="unsupported_stt")
