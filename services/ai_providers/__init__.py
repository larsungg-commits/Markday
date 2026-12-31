"""Registry of pluggable AI/STT providers for Markday."""
from __future__ import annotations

from services.ai_providers.base import BaseAIProvider, ProviderError, redact_secret
from services.ai_providers.gemini_provider import GeminiProvider
from services.ai_providers.openai_compat import OpenAICompatProvider
from services.storage import get_config


def get_provider(name: str = "") -> BaseAIProvider:
    """Returns configured AI provider instance ('gemini', 'openai', 'groq', 'openrouter', 'ollama')."""
    cfg = get_config() or {}
    target = str(name or cfg.get("ai_provider") or "gemini").strip().lower()
    if target == "gemini" or not target:
        return GeminiProvider()
    if target == "groq":
        return OpenAICompatProvider(
            base_url="https://api.groq.com/openai/v1",
            secret_key="groq_api_key",
            default_model="llama-3.3-70b-versatile",
            stt_model="whisper-large-v3-turbo",
        )
    if target == "openrouter":
        return OpenAICompatProvider(
            base_url="https://openrouter.ai/api/v1",
            secret_key="openrouter_api_key",
            default_model="google/gemini-2.5-flash-lite",
        )
    if target == "ollama":
        return OpenAICompatProvider(
            base_url=str(cfg.get("ai_base_url") or "http://127.0.0.1:11434/v1"),
            secret_key="ollama_api_key",
            default_model=str(cfg.get("ai_model") or "qwen2.5:7b"),
        )
    return OpenAICompatProvider(
        base_url=str(cfg.get("ai_base_url") or "https://api.openai.com/v1"),
        secret_key="openai_api_key",
        default_model=str(cfg.get("ai_model") or "gpt-4o-mini"),
    )


__all__ = [
    "BaseAIProvider",
    "GeminiProvider",
    "OpenAICompatProvider",
    "ProviderError",
    "get_provider",
    "redact_secret",
]
