from __future__ import annotations

import logging
import os
import tempfile
import threading
import time

from .base import TTSError, TTSProvider

log = logging.getLogger("tts")

# One model per process: loading XTTS takes several seconds, and torch models
# are not safe to call from several threads at once (Streamlit uses threads).
_MODEL = None
_MODEL_KEY = None
_LOCK = threading.Lock()


def _pick_device(requested: str) -> str:
    if requested and requested != "auto":
        return requested
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
    except Exception:
        pass
    return "cpu"  # Apple "mps" is opt-in (XTTS_DEVICE=mps): not every XTTS op runs on it


class XTTSProvider(TTSProvider):
    """Coqui XTTS-v2, a free open-weight neural voice. Meant for a GPU runtime (Colab).

    Uses the maintained `coqui-tts` package (`from TTS.api import TTS`). The model
    (~2 GB) downloads on first use into the Coqui cache. Released under the Coqui
    Public Model License (non-commercial use); set COQUI_TOS_AGREED=1 to accept it
    without an interactive prompt. Output is 24 kHz WAV.
    """

    name = "xtts"
    max_chars = 1000  # XTTS splits into sentences itself (limit ~250 chars per sentence)
    formats = ("wav",)

    def is_available(self) -> bool:
        try:
            import TTS.api  # noqa: F401
        except Exception:
            return False
        if self.config.xtts_require_gpu and _pick_device(self.config.xtts_device) != "cuda":
            # Meant for Colab's GPU. On a laptop the fallback voice is used instead of
            # a slow CPU run (set XTTS_REQUIRE_GPU=0 to allow it anyway).
            log.info("xtts skipped: no CUDA GPU (XTTS_REQUIRE_GPU=1)")
            return False
        return True

    def cache_identity(self) -> str:
        c = self.config
        return f"xtts|{c.xtts_model}|{c.xtts_speaker_wav or c.xtts_speaker}|{c.xtts_language}|{c.speed}"

    def _model(self):
        global _MODEL, _MODEL_KEY
        key = (self.config.xtts_model, self.config.xtts_device)
        if _MODEL is None or _MODEL_KEY != key:
            if self.config.coqui_tos_agreed:
                os.environ["COQUI_TOS_AGREED"] = "1"
            from TTS.api import TTS

            device = _pick_device(self.config.xtts_device)
            t0 = time.perf_counter()
            log.info("loading %s on %s (first run downloads ~2 GB)", self.config.xtts_model, device)
            try:
                _MODEL = TTS(model_name=self.config.xtts_model, progress_bar=False).to(device)
            except EOFError as e:  # license prompt with no terminal
                raise TTSError("XTTS needs the Coqui license accepted: set COQUI_TOS_AGREED=1",
                               retryable=False) from e
            _MODEL_KEY = key
            log.info("xtts loaded in %.1fs", time.perf_counter() - t0)
        return _MODEL

    def synthesize(self, text: str, audio_format: str) -> bytes:
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        c = self.config
        try:
            with _LOCK:
                model = self._model()
                kwargs = {"language": c.xtts_language, "file_path": path, "split_sentences": True}
                if c.xtts_speaker_wav:
                    kwargs["speaker_wav"] = c.xtts_speaker_wav  # voice cloning from a 6-30 s clip
                else:
                    kwargs["speaker"] = c.xtts_speaker
                if c.speed != 1.0:
                    kwargs["speed"] = c.speed
                model.tts_to_file(text=text, **kwargs)
            with open(path, "rb") as f:
                data = f.read()
            if data[:4] != b"RIFF":
                raise TTSError("XTTS produced no WAV audio", retryable=False)
            return data
        except TTSError:
            raise
        except (MemoryError, RuntimeError) as e:
            # torch errors are deterministic for a given input; go to the next provider
            raise TTSError(f"XTTS failed: {e}", retryable=False) from e
        except Exception as e:
            raise TTSError(f"XTTS failed: {e}") from e
        finally:
            try:
                os.remove(path)
            except OSError:
                pass


def preload(config=None) -> None:
    """Load XTTS ahead of time (e.g. at Streamlit start) so the first answer isn't slow."""
    from ..config import TTSConfig

    XTTSProvider(config or TTSConfig.from_env())._model()
