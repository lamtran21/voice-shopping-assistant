from __future__ import annotations

import os

from .base import TTSError, TTSProvider


class OpenAITTSProvider(TTSProvider):
    name = "openai"
    max_chars = 4000  # API limit is 4096 characters
    formats = ("mp3", "wav", "opus", "aac", "flac", "pcm")

    def is_available(self) -> bool:
        if not os.getenv("OPENAI_API_KEY"):
            return False
        try:
            import openai  # noqa: F401
        except ImportError:
            return False
        return True

    def cache_identity(self) -> str:
        c = self.config
        instr = c.openai_instructions if c.openai_model.startswith("gpt-4o") else ""
        return f"openai|{c.openai_model}|{c.openai_voice}|{c.speed}|{instr}"

    def synthesize(self, text: str, audio_format: str) -> bytes:
        import openai

        client = openai.OpenAI(timeout=self.config.timeout_s, max_retries=0)
        kwargs = dict(
            model=self.config.openai_model,
            voice=self.config.openai_voice,
            input=text,
            response_format=audio_format,
            speed=self.config.speed,
        )
        # Only the gpt-4o TTS models accept style instructions.
        if self.config.openai_model.startswith("gpt-4o") and self.config.openai_instructions:
            kwargs["instructions"] = self.config.openai_instructions
        try:
            response = client.audio.speech.create(**kwargs)
            return response.read() if hasattr(response, "read") else response.content
        except (openai.AuthenticationError, openai.PermissionDeniedError, openai.BadRequestError) as e:
            raise TTSError(f"OpenAI TTS rejected the request: {e}", retryable=False) from e
        except Exception as e:  # timeouts, 429, 5xx, connection errors
            raise TTSError(f"OpenAI TTS failed: {e}") from e
