"""Speech-to-text (ASR) for the voice shopping assistant.

    from asr import transcribe
    t = transcribe("question.wav")        # WAV/MP3/M4A path, bytes, or 16 kHz float32 numpy array
    t.text, t.segments                    # [{"start": 0.0, "end": 2.4, "text": "..."}]

Default engine: faster-whisper (local Whisper). Settings via env vars, see asr/README.md.
"""

from .whisper import ASRConfig, Transcript, get_transcriber, reset_transcriber, transcribe

__all__ = ["ASRConfig", "Transcript", "get_transcriber", "reset_transcriber", "transcribe"]
