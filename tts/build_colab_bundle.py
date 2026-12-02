"""Pack the code Colab needs into one zip, so Colab never runs stale files.

    python tts/build_colab_bundle.py        # writes colab_bundle.zip in the repo root (git-ignored)

Upload that one file to Colab (VS Code Explorer > right-click colab_bundle.zip > Upload to Colab).
Cell 2 of tts/Voice_Chat_Colab.ipynb unpacks it fresh every run and prints its build stamp.
Keys are never packed: .env stays on your laptop (cell 8 asks for the Serper key instead).
"""

from __future__ import annotations

import hashlib
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "colab_bundle.zip"
INCLUDE = [
    "asr", "voice", "tts", "mcp_server",
    "Agentic RAG + LangGraph/PipelineNotebook.ipynb",
    "EDA + Data Processing/amazon_products_toys_processed.json",
    "requirements.txt", ".env.example",
]
SKIP_DIRS = {"__pycache__", "logs", ".ipynb_checkpoints"}
SKIP_SUFFIXES = {".pyc", ".zip"}


def files():
    for item in INCLUDE:
        p = ROOT / item
        if p.is_file():
            yield p
        elif p.is_dir():
            for f in sorted(p.rglob("*")):
                rel = f.relative_to(ROOT)
                if (f.is_file() and not SKIP_DIRS & set(rel.parts) and f.suffix not in SKIP_SUFFIXES
                        and not f.name.startswith(".env")):
                    yield f


def build() -> str:
    found = list(files())
    digest = hashlib.sha256()
    for f in found:
        digest.update(str(f.relative_to(ROOT)).encode()); digest.update(f.read_bytes())
    stamp = f"{time.strftime('%Y-%m-%d %H:%M:%S')} code {digest.hexdigest()[:10]}"
    tmp = OUT.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in found:
            z.write(f, f.relative_to(ROOT).as_posix())
        z.writestr("BUNDLE_VERSION.txt", stamp + "\n")
    tmp.replace(OUT)
    return f"{OUT.name}: {len(found)} files, {OUT.stat().st_size / 1e6:.1f} MB, built {stamp}"


def is_stale() -> bool:
    """True when any packed file is newer than the zip (or the zip is missing)."""
    if not OUT.exists():
        return True
    built = OUT.stat().st_mtime
    return any(f.stat().st_mtime > built for f in files())


if __name__ == "__main__":
    # --if-stale: rebuild only when code changed (cheap; used by the automatic Claude Code hook)
    if "--if-stale" in sys.argv and not is_stale():
        sys.exit(0)
    print(build())
