"""TTS configuration, read from environment variables.

Every setting has a safe default so the pipeline works with no .env at all
(it falls back to the offline engine, then to a silent clip).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str) -> str:
    value = os.getenv(name)
    return default if value is None or value.strip() == "" else value.strip()


def _env_bool(name: str, default: bool) -> bool:
    return _env(name, str(default)).lower() in {"1", "true", "yes", "on"}


def _env_list(name: str, default: str) -> list[str]:
    return [p.strip().lower() for p in _env(name, default).split(",") if p.strip()]


@dataclass
class TTSConfig:
    # Provider selection
    provider: str = "openai"
    fallbacks: list[str] = field(default_factory=lambda: ["pyttsx3", "silent"])

    # Output
    audio_format: str = "mp3"  # mp3 | wav (provider support varies, see README)
    speed: float = 1.0

    # OpenAI
    openai_model: str = "gpt-4o-mini-tts"
    openai_voice: str = "alloy"
    openai_instructions: str = (
        "Speak like a friendly, upbeat shopping assistant. Clear and natural pace."
    )

    # ElevenLabs
    elevenlabs_voice_id: str = "21m00Tcm4TlvDq8ikWAM"
    elevenlabs_model: str = "eleven_flash_v2_5"

    # Offline (pyttsx3)
    pyttsx3_rate: int = 175

    # Reliability
    timeout_s: float = 20.0
    max_retries: int = 2
    backoff_s: float = 0.5

    # Caching
    cache_enabled: bool = True
    cache_dir: Path = Path(".cache/tts")

    # Spoken summary
    max_seconds: float = 15.0
    words_per_minute: int = 160

    @classmethod
    def from_env(cls) -> "TTSConfig":
        return cls(
            provider=_env("TTS_PROVIDER", "openai").lower(),
            fallbacks=_env_list("TTS_FALLBACK_PROVIDERS", "pyttsx3,silent"),
            audio_format=_env("TTS_FORMAT", "mp3").lower(),
            speed=float(_env("TTS_SPEED", "1.0")),
            openai_model=_env("OPENAI_TTS_MODEL", "gpt-4o-mini-tts"),
            openai_voice=_env("OPENAI_TTS_VOICE", "alloy"),
            openai_instructions=_env("OPENAI_TTS_INSTRUCTIONS", cls.openai_instructions),
            elevenlabs_voice_id=_env("ELEVENLABS_VOICE_ID", cls.elevenlabs_voice_id),
            elevenlabs_model=_env("ELEVENLABS_MODEL", cls.elevenlabs_model),
            pyttsx3_rate=int(_env("PYTTSX3_RATE", "175")),
            timeout_s=float(_env("TTS_TIMEOUT_S", "20")),
            max_retries=int(_env("TTS_MAX_RETRIES", "2")),
            backoff_s=float(_env("TTS_BACKOFF_S", "0.5")),
            cache_enabled=_env_bool("TTS_CACHE_ENABLED", True),
            cache_dir=Path(_env("TTS_CACHE_DIR", ".cache/tts")),
            max_seconds=float(_env("TTS_MAX_SECONDS", "15")),
            words_per_minute=int(_env("TTS_WORDS_PER_MINUTE", "160")),
        )

    @property
    def provider_chain(self) -> list[str]:
        """Primary provider followed by fallbacks, without duplicates."""
        chain: list[str] = []
        for name in [self.provider, *self.fallbacks]:
            if name and name not in chain:
                chain.append(name)
        return chain

    @property
    def max_words(self) -> int:
        """Word budget that fits in max_seconds at the configured speaking rate."""
        return max(5, int(self.max_seconds * self.words_per_minute * self.speed / 60))
