"""Content-addressed disk cache for synthesized audio.

Key = sha256(provider settings + format + text). Repeated demo questions and
re-renders of the Streamlit page cost nothing and play instantly.
"""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
from pathlib import Path

log = logging.getLogger("tts.cache")


class AudioCache:
    def __init__(self, directory: Path | str, enabled: bool = True):
        self.dir = Path(directory)
        self.enabled = enabled

    @staticmethod
    def key(identity: str, audio_format: str, text: str) -> str:
        return hashlib.sha256(f"{identity}\x1f{audio_format}\x1f{text}".encode()).hexdigest()

    def path(self, key: str, audio_format: str) -> Path:
        return self.dir / key[:2] / f"{key}.{audio_format}"

    def get(self, key: str, audio_format: str) -> bytes | None:
        if not self.enabled:
            return None
        p = self.path(key, audio_format)
        try:
            data = p.read_bytes()
            return data or None
        except FileNotFoundError:
            return None
        except OSError as e:
            log.warning("tts cache read failed: %s", e)
            return None

    def put(self, key: str, audio_format: str, data: bytes) -> Path | None:
        if not self.enabled or not data:
            return None
        p = self.path(key, audio_format)
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            # Atomic write so a half-written file is never served.
            fd, tmp = tempfile.mkstemp(dir=p.parent, suffix=".part")
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, p)
            return p
        except OSError as e:
            log.warning("tts cache write failed: %s", e)
            return None
