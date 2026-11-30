from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading

from .base import TTSError, TTSProvider

# pyttsx3 drivers are not thread-safe (Streamlit reruns use threads).
_LOCK = threading.Lock()


class Pyttsx3TTSProvider(TTSProvider):
    """Offline TTS using the OS voice (macOS NSSpeech, Windows SAPI5, Linux eSpeak).

    No API key or network. Lower quality, but keeps the demo talking if the
    cloud provider is down. Output is WAV.
    """

    name = "pyttsx3"
    max_chars = 10_000
    formats = ("wav",)

    def is_available(self) -> bool:
        try:
            import pyttsx3  # noqa: F401
        except ImportError:
            return False
        return True

    def cache_identity(self) -> str:
        return f"pyttsx3|{self.config.pyttsx3_rate}"

    def synthesize(self, text: str, audio_format: str) -> bytes:
        import pyttsx3

        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            with _LOCK:
                engine = pyttsx3.init()
                engine.setProperty("rate", int(self.config.pyttsx3_rate * self.config.speed))
                engine.save_to_file(text, path)
                engine.runAndWait()
                engine.stop()
            with open(path, "rb") as f:
                data = f.read()
            if not data:
                raise TTSError("pyttsx3 produced an empty file", retryable=False)
            if data[:4] == b"FORM":  # macOS NSSpeech writes AIFF whatever the extension
                data = aiff_to_wav(path, self.config.timeout_s)
            if data[:4] != b"RIFF":
                raise TTSError("pyttsx3 output is not WAV", retryable=False)
            return data
        except TTSError:
            raise
        except Exception as e:
            raise TTSError(f"pyttsx3 failed: {e}", retryable=False) from e
        finally:
            try:
                os.remove(path)
            except OSError:
                pass


def aiff_to_wav(path: str, timeout: float = 20.0) -> bytes:
    """Convert an AIFF file to 16-bit PCM WAV with macOS's built-in afconvert."""
    tool = shutil.which("afconvert")
    if not tool:
        raise TTSError(f"pyttsx3 wrote AIFF and afconvert is missing ({sys.platform})", retryable=False)
    fd, out = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        subprocess.run([tool, "-f", "WAVE", "-d", "LEI16", path, out], check=True,
                       capture_output=True, timeout=timeout)
        with open(out, "rb") as f:
            return f.read()
    except (subprocess.SubprocessError, OSError) as e:
        raise TTSError(f"AIFF to WAV conversion failed: {e}", retryable=False) from e
    finally:
        try:
            os.remove(out)
        except OSError:
            pass
