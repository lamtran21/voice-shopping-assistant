"""CLI: python -m tts "text to speak" [-o out.mp3] [--raw] [--provider openai]"""

from __future__ import annotations

import argparse
import logging
import os
import sys

from . import reset_pipeline, save, speak_answer, synthesize_speech


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tts", description=__doc__)
    ap.add_argument("text", nargs="?", help="text or markdown answer; reads stdin if omitted")
    ap.add_argument("-o", "--out", help="output file (default tts_out.<format>)")
    ap.add_argument("--raw", action="store_true", help="speak the full text, no 15 s summary")
    ap.add_argument("--provider", help="override TTS_PROVIDER for this run")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if args.provider:
        os.environ["TTS_PROVIDER"] = args.provider
        reset_pipeline()
    text = args.text if args.text is not None else sys.stdin.read()
    result = synthesize_speech(text) if args.raw else speak_answer(text)
    out = save(result, args.out or f"tts_out.{result.audio_format}")
    print(f"{out}  provider={result.provider}  ~{result.est_seconds}s  cached={result.cached}")
    print(f"spoken: {result.text}")
    if result.errors:
        print("fallbacks: " + "; ".join(result.errors))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
