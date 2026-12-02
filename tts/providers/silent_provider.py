from __future__ import annotations

import io
import wave

from .base import TTSProvider


class SilentTTSProvider(TTSProvider):
    """Last-resort fallback: a short silent WAV.

    It never fails, so the UI and the graph always get a playable result and the
    on-screen answer still shows. The result's `provider` field is "silent",
    which the UI can use to show "voice unavailable".
    """

    name = "silent"
    max_chars = 1_000_000
    formats = ("wav",)

    def synthesize(self, text: str, audio_format: str) -> bytes:
        return silent_wav(0.5)


def silent_wav(seconds: float, rate: int = 16_000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * seconds))
    return buf.getvalue()
