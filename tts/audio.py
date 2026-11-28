"""Small audio helpers: joining chunks, durations, MIME types."""

from __future__ import annotations

import io
import wave

MIME_TYPES = {
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "opus": "audio/ogg",
    "aac": "audio/aac",
    "flac": "audio/flac",
    "pcm": "audio/L16",
}


def mime_type(audio_format: str) -> str:
    return MIME_TYPES.get(audio_format, "application/octet-stream")


def join_audio(parts: list[bytes], audio_format: str) -> bytes:
    """Concatenate chunk audio. WAV is re-muxed properly; MP3 frames can be appended."""
    parts = [p for p in parts if p]
    if not parts:
        return b""
    if len(parts) == 1:
        return parts[0]
    if audio_format == "wav":
        return _join_wav(parts)
    return b"".join(parts)


def _join_wav(parts: list[bytes]) -> bytes:
    out = io.BytesIO()
    params = None
    with wave.open(out, "wb") as dst:
        for part in parts:
            with wave.open(io.BytesIO(part), "rb") as src:
                if params is None:
                    params = src.getparams()
                    dst.setparams(params)
                elif src.getparams()[:3] != params[:3]:
                    raise ValueError("cannot join WAV chunks with different formats")
                dst.writeframes(src.readframes(src.getnframes()))
    return out.getvalue()


def wav_duration(data: bytes) -> float | None:
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            return round(w.getnframes() / float(w.getframerate()), 2)
    except Exception:
        return None
