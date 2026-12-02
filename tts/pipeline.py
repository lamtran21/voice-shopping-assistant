"""Fragment-based TTS pipeline.

    answer -> spoken summary (<= ~15 s) -> chunks -> provider (cache, retries,
    timeout, fallback chain) -> joined audio -> TTSResult

Never raises on provider failure: the last fallback ("silent") always succeeds,
and the result records which providers failed and why.
"""

from __future__ import annotations

import base64
import logging
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from .audio import join_audio, mime_type, wav_duration
from .cache import AudioCache
from .config import TTSConfig
from .providers import TTSError, TTSProvider, get_provider
from .text import chunk_text, clean_for_speech, estimate_seconds, make_spoken_summary

log = logging.getLogger("tts")


@dataclass
class TTSResult:
    audio: bytes
    audio_format: str
    provider: str
    text: str                      # exactly what was spoken
    est_seconds: float             # from word count; real length for WAV
    cached: bool = False
    latency_ms: int = 0
    chunks: int = 1
    errors: list[str] = field(default_factory=list)
    path: str | None = None        # cache file, handy for st.audio(path)

    @property
    def mime_type(self) -> str:
        return mime_type(self.audio_format)

    @property
    def ok(self) -> bool:
        """False when only the silent fallback worked (voice unavailable)."""
        return self.provider != "silent" and bool(self.audio)

    def to_dict(self, include_audio: bool = False) -> dict[str, Any]:
        """JSON-safe dict for the LangGraph state, step log and ProofAgent traces."""
        d = asdict(self)
        d.pop("audio")
        d["mime_type"] = self.mime_type
        d["ok"] = self.ok
        d["bytes"] = len(self.audio)
        if include_audio:
            d["audio_b64"] = base64.b64encode(self.audio).decode()
        return d


class TTSPipeline:
    def __init__(self, config: TTSConfig | None = None,
                 providers: list[TTSProvider] | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.config = config or TTSConfig.from_env()
        self._providers = providers  # injected in tests
        self.cache = AudioCache(self.config.cache_dir, self.config.cache_enabled)
        self._sleep = sleep

    # -- providers ---------------------------------------------------------

    def providers(self) -> list[TTSProvider]:
        if self._providers is not None:
            return self._providers
        chain = []
        for name in self.config.provider_chain:
            try:
                p = get_provider(name, self.config)
            except ValueError as e:
                log.warning("%s", e)
                continue
            if p.is_available():
                chain.append(p)
            else:
                log.info("provider %s not available (missing key or package), skipping", name)
        if not any(p.name == "silent" for p in chain):
            chain.append(get_provider("silent", self.config))
        return chain

    # -- public API --------------------------------------------------------

    def speak(self, answer: str | Mapping[str, Any] | None,
              products: Iterable[Mapping[str, Any]] | None = None,
              llm: Callable[[str], str] | None = None) -> TTSResult:
        """Summarise the answerer output to <= max_seconds of speech, then synthesize it."""
        summary = make_spoken_summary(answer, max_words=self.config.max_words, products=products,
                                      llm=llm, max_seconds=self.config.max_seconds)
        return self.synthesize(summary, clean=False)

    def synthesize(self, text: str, clean: bool = True) -> TTSResult:
        """Synthesize text as given (cleaned of markdown, but not shortened)."""
        start = time.perf_counter()
        spoken = clean_for_speech(text) if clean else text.strip()
        errors: list[str] = []
        if not spoken:
            spoken = "Sorry, I don't have an answer to read out."

        for provider in self.providers():
            fmt = provider.output_format(self.config.audio_format)
            try:
                audio, cached, n_chunks, path = self._run_provider(provider, spoken, fmt)
            except TTSError as e:
                errors.append(f"{provider.name}: {e}")
                log.warning("provider %s failed, trying next: %s", provider.name, e)
                continue
            secs = wav_duration(audio) if fmt == "wav" else None
            result = TTSResult(
                audio=audio, audio_format=fmt, provider=provider.name, text=spoken,
                est_seconds=secs or estimate_seconds(spoken, int(self.config.words_per_minute * self.config.speed)),
                cached=cached, latency_ms=int((time.perf_counter() - start) * 1000),
                chunks=n_chunks, errors=errors, path=path,
            )
            log.info("provider=%s cached=%s chunks=%d words=%d est=%.1fs latency=%dms text=%r",
                     result.provider, result.cached, result.chunks, len(spoken.split()),
                     result.est_seconds, result.latency_ms, spoken[:80])
            return result

        # Only reachable when injected providers all fail.
        raise TTSError("all TTS providers failed: " + "; ".join(errors), retryable=False)

    # -- internals ---------------------------------------------------------

    def _run_provider(self, provider: TTSProvider, text: str, fmt: str):
        identity = provider.cache_identity()
        key = self.cache.key(identity, fmt, text)
        if provider.name != "silent":
            hit = self.cache.get(key, fmt)
            if hit:
                return hit, True, 1, str(self.cache.path(key, fmt))

        chunks = chunk_text(text, provider.max_chars)
        parts = [self._with_retries(provider, c, fmt) for c in chunks]
        audio = join_audio(parts, fmt)
        if not audio:
            raise TTSError("provider returned no audio")
        path = None
        if provider.name != "silent":
            saved = self.cache.put(key, fmt, audio)
            path = str(saved) if saved else None
        return audio, False, len(chunks), path

    def _with_retries(self, provider: TTSProvider, text: str, fmt: str) -> bytes:
        attempts = 1 + max(0, self.config.max_retries)
        last: TTSError | None = None
        for attempt in range(1, attempts + 1):
            try:
                data = provider.synthesize(text, fmt)
                if not data:
                    raise TTSError("empty audio")
                return data
            except TTSError as e:
                last = e
            except Exception as e:  # unexpected provider bug: treat as retryable
                last = TTSError(f"{type(e).__name__}: {e}")
            if not last.retryable or attempt == attempts:
                break
            delay = self.config.backoff_s * (2 ** (attempt - 1))
            log.info("%s attempt %d/%d failed (%s), retrying in %.1fs",
                     provider.name, attempt, attempts, last, delay)
            self._sleep(delay)
        assert last is not None
        raise last


# -- module-level helpers (what the UI and the graph call) -----------------

_default: TTSPipeline | None = None


def get_pipeline() -> TTSPipeline:
    """Shared pipeline built from env vars on first use."""
    global _default
    if _default is None:
        _default = TTSPipeline()
    return _default


def reset_pipeline() -> None:
    """Forget the shared pipeline (after changing env vars, or in tests)."""
    global _default
    _default = None


def speak_answer(answer: str | Mapping[str, Any] | None,
                 products: Iterable[Mapping[str, Any]] | None = None,
                 llm: Callable[[str], str] | None = None) -> TTSResult:
    """One call from the answerer output to playable audio (~15 s max)."""
    return get_pipeline().speak(answer, products=products, llm=llm)


def synthesize_speech(text: str) -> TTSResult:
    """Read arbitrary text aloud (cleaned, not shortened)."""
    return get_pipeline().synthesize(text)


def save(result: TTSResult, path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(result.audio)
    return p
