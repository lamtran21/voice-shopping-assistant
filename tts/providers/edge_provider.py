from __future__ import annotations

import asyncio
import threading

from .base import TTSError, TTSProvider


class EdgeTTSProvider(TTSProvider):
    """Microsoft Edge "Read aloud" neural voices via the `edge-tts` package.

    Free, no API key, no model download (a ~100 KB package). Needs internet:
    text goes to Microsoft's speech service. Output is 24 kHz MP3.
    """

    name = "edge"
    max_chars = 3000
    formats = ("mp3",)

    def is_available(self) -> bool:
        try:
            import edge_tts  # noqa: F401
        except ImportError:
            return False
        return True

    def cache_identity(self) -> str:
        c = self.config
        return f"edge|{c.edge_voice}|{_rate(c.speed)}|{c.edge_pitch}"

    def synthesize(self, text: str, audio_format: str) -> bytes:
        import edge_tts

        c = self.config

        async def run() -> bytes:
            comm = edge_tts.Communicate(
                text, c.edge_voice, rate=_rate(c.speed), pitch=c.edge_pitch,
                connect_timeout=int(c.timeout_s), receive_timeout=int(c.timeout_s) * 3,
            )
            audio = bytearray()
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    audio += chunk["data"]
            return bytes(audio)

        try:
            data = _run_async(run(), timeout=c.timeout_s * 4)
        except TimeoutError as e:
            raise TTSError("Edge TTS timed out") from e
        except Exception as e:
            # A bad voice name is a ValueError or NoAudioReceived: retrying won't help.
            retryable = type(e).__name__ not in {"ValueError", "NoAudioReceived"}
            raise TTSError(f"Edge TTS failed: {type(e).__name__}: {e}", retryable=retryable) from e
        if not data:
            raise TTSError("Edge TTS returned no audio")
        return data


def _rate(speed: float) -> str:
    pct = round((speed - 1.0) * 100)
    return f"{pct:+d}%"


def _run_async(coro, timeout: float):
    """Run a coroutine from sync code, even inside Jupyter/Colab (which already has a loop)."""
    result: dict = {}

    def target():
        try:
            result["value"] = asyncio.run(coro)
        except BaseException as e:  # noqa: BLE001
            result["error"] = e

    t = threading.Thread(target=target, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise TimeoutError
    if "error" in result:
        raise result["error"]
    return result["value"]
