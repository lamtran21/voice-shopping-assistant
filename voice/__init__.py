"""Voice-to-voice conversation loop: mic -> Whisper (asr/) -> agent -> TTS (tts/) -> speaker.

Colab:     from voice.colab import converse; converse(run_agent)
Any notebook (VS Code + Colab kernel too):  from voice.web import launch; launch(run_agent)
"""

from .conversation import Turn, VoiceSession, echo_agent, is_goodbye

__all__ = ["Turn", "VoiceSession", "echo_agent", "is_goodbye"]
