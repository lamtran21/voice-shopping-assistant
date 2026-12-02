"""Provider interface. Add a provider by subclassing TTSProvider and registering it."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..config import TTSConfig


class TTSError(RuntimeError):
    """A synthesis attempt failed. `retryable` says whether trying again may help."""

    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


class TTSProvider(ABC):
    name: str = "base"
    #: Longest text accepted in one request; longer text is chunked by the pipeline.
    max_chars: int = 4000
    #: Formats this provider can produce natively.
    formats: tuple[str, ...] = ("mp3", "wav")

    def __init__(self, config: TTSConfig):
        self.config = config

    def is_available(self) -> bool:
        """Cheap check (API key present, package installed). No network calls."""
        return True

    def output_format(self, requested: str) -> str:
        return requested if requested in self.formats else self.formats[0]

    def cache_identity(self) -> str:
        """Settings that change the audio, used in the cache key."""
        return self.name

    @abstractmethod
    def synthesize(self, text: str, audio_format: str) -> bytes:
        """Return encoded audio bytes in `audio_format` (from output_format())."""
