"""Provider registry. Register a new provider with `register("name", Class)`."""

from __future__ import annotations

from ..config import TTSConfig
from .base import TTSError, TTSProvider
from .edge_provider import EdgeTTSProvider
from .elevenlabs_provider import ElevenLabsTTSProvider
from .openai_provider import OpenAITTSProvider
from .pyttsx3_provider import Pyttsx3TTSProvider
from .silent_provider import SilentTTSProvider
from .xtts_provider import XTTSProvider

PROVIDERS: dict[str, type[TTSProvider]] = {
    "edge": EdgeTTSProvider,
    "xtts": XTTSProvider,
    "coqui": XTTSProvider,
    "openai": OpenAITTSProvider,
    "elevenlabs": ElevenLabsTTSProvider,
    "pyttsx3": Pyttsx3TTSProvider,
    "silent": SilentTTSProvider,
}


def register(name: str, cls: type[TTSProvider]) -> None:
    PROVIDERS[name.lower()] = cls


def get_provider(name: str, config: TTSConfig) -> TTSProvider:
    try:
        return PROVIDERS[name.lower()](config)
    except KeyError:
        raise ValueError(f"Unknown TTS provider {name!r}. Known: {sorted(PROVIDERS)}") from None


__all__ = ["PROVIDERS", "TTSError", "TTSProvider", "get_provider", "register"]
