"""Fragment-based Whisper transcription (faster-whisper), with timestamps."""

from __future__ import annotations

import io
import logging
import os
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any

log = logging.getLogger("asr")


def _env(name: str, default: str) -> str:
    v = os.getenv(name)
    return default if v is None or not v.strip() else v.strip()


@dataclass
class ASRConfig:
    model: str = "tiny.en"        # tiny.en (~75 MB), base.en (~145 MB), small.en (~480 MB), large-v3 (~3 GB)
    device: str = "auto"          # auto | cpu | cuda
    compute_type: str = "auto"    # auto -> int8 on CPU, float16 on GPU
    language: str = "en"          # "" = auto-detect (use a multilingual model, not *.en)
    beam_size: int = 1            # 1 = greedy, fastest; 5 = a little more accurate
    vad_filter: bool = True       # skip silence before/after speech
    initial_prompt: str = ("Shopping assistant for toys, games, and home and kitchen products. "
                           "Prices like under twenty dollars.")

    @classmethod
    def from_env(cls) -> "ASRConfig":
        return cls(
            model=_env("ASR_MODEL", cls.model),
            device=_env("ASR_DEVICE", cls.device).lower(),
            compute_type=_env("ASR_COMPUTE_TYPE", cls.compute_type),
            language=os.getenv("ASR_LANGUAGE", cls.language).strip(),
            beam_size=int(_env("ASR_BEAM_SIZE", str(cls.beam_size))),
            vad_filter=_env("ASR_VAD", "1").lower() in {"1", "true", "yes", "on"},
            initial_prompt=_env("ASR_INITIAL_PROMPT", cls.initial_prompt),
        )


@dataclass
class Transcript:
    text: str
    language: str | None = None
    duration_s: float | None = None      # length of the audio
    latency_ms: int = 0
    segments: list[dict[str, Any]] = field(default_factory=list)  # [{start, end, text}]
    model: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Transcriber:
    def __init__(self, config: ASRConfig | None = None):
        self.config = config or ASRConfig.from_env()
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel

            c = self.config
            device = c.device
            if device == "auto":
                try:
                    import ctranslate2
                    device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
                except Exception:
                    device = "cpu"
            compute = c.compute_type if c.compute_type != "auto" else ("float16" if device == "cuda" else "int8")
            t0 = time.perf_counter()
            log.info("loading whisper %s on %s (%s); first run downloads it", c.model, device, compute)
            self._model = WhisperModel(c.model, device=device, compute_type=compute)
            log.info("whisper loaded in %.1fs", time.perf_counter() - t0)
        return self._model

    def transcribe(self, audio) -> Transcript:
        """audio: file path, raw file bytes (wav/mp3/webm...), file object, or 16 kHz mono float32 array."""
        if isinstance(audio, (bytes, bytearray)):
            audio = io.BytesIO(audio)
        if not hasattr(audio, "dtype"):          # a file: decode here, not in faster-whisper (see decode_audio)
            audio = decode_audio(audio)
        c = self.config
        t0 = time.perf_counter()
        with self._lock:
            model = self._load()
            segments, info = model.transcribe(
                audio, language=c.language or None, beam_size=c.beam_size,
                vad_filter=c.vad_filter, initial_prompt=c.initial_prompt or None,
                condition_on_previous_text=False,
            )
            segs = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()}
                    for s in segments]  # generator: decoding happens here
        text = " ".join(s["text"] for s in segs).strip()
        result = Transcript(text=text, language=getattr(info, "language", None),
                            duration_s=round(getattr(info, "duration", 0.0) or 0.0, 2),
                            latency_ms=int((time.perf_counter() - t0) * 1000), segments=segs, model=c.model)
        log.info("asr: %d segments, %.1fs audio, %dms, text=%r", len(segs), result.duration_s or 0,
                 result.latency_ms, text[:80])
        return result


def decode_audio(source, sampling_rate: int = 16000):
    """Any audio file (path, bytes buffer or file object) -> 16 kHz mono float32 numpy array.

    faster-whisper 1.2.1 has its own decoder, but it passes `metadata_errors` to av.open(), which
    PyAV 19 removed, so every recording failed. This uses only PyAV calls that all versions have.
    """
    import av
    import numpy as np

    resampler = av.AudioResampler(format="s16", layout="mono", rate=sampling_rate)
    chunks = []
    with av.open(source, mode="r") as container:
        for frame in container.decode(audio=0):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray().reshape(-1))
        for out in resampler.resample(None):       # flush what the resampler still holds
            chunks.append(out.to_ndarray().reshape(-1))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32) / 32768.0


_default: Transcriber | None = None


def get_transcriber() -> Transcriber:
    global _default
    if _default is None:
        _default = Transcriber()
    return _default


def reset_transcriber() -> None:
    global _default
    _default = None


def transcribe(audio) -> Transcript:
    return get_transcriber().transcribe(audio)
