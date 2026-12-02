from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .base import TTSError, TTSProvider

_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format={fmt}"


class ElevenLabsTTSProvider(TTSProvider):
    """ElevenLabs over plain HTTPS, so it needs no extra package."""

    name = "elevenlabs"
    max_chars = 2500
    formats = ("mp3",)

    def is_available(self) -> bool:
        return bool(os.getenv("ELEVENLABS_API_KEY"))

    def cache_identity(self) -> str:
        c = self.config
        return f"elevenlabs|{c.elevenlabs_model}|{c.elevenlabs_voice_id}"

    def synthesize(self, text: str, audio_format: str) -> bytes:
        url = _URL.format(voice_id=self.config.elevenlabs_voice_id, fmt="mp3_44100_128")
        body = json.dumps({"text": text, "model_id": self.config.elevenlabs_model}).encode()
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "xi-api-key": os.environ["ELEVENLABS_API_KEY"],
                "Content-Type": "application/json",
                "Accept": "audio/mpeg",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout_s) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            retryable = e.code == 429 or e.code >= 500
            raise TTSError(f"ElevenLabs HTTP {e.code}", retryable=retryable) from e
        except Exception as e:
            raise TTSError(f"ElevenLabs failed: {e}") from e
