"""Offline tests for voice/ and asr/ (no Whisper, XTTS or Gradio needed)."""

from types import SimpleNamespace

from asr import ASRConfig
from voice import VoiceSession, echo_agent, is_goodbye


class FakeTranscriber:
    def transcribe(self, audio):
        return SimpleNamespace(text="a science kit for kids under thirty dollars", to_dict=lambda: {"text": "..."})


class FakeTTS:
    def speak(self, final):
        return SimpleNamespace(text=final["spoken"], audio=b"RIFF", mime_type="audio/wav",
                               to_dict=lambda: {"provider": "fake", "errors": []})


def session(agent=None):
    return VoiceSession(agent=agent, transcriber=FakeTranscriber(), tts_pipeline=FakeTTS())


def test_audio_turn_passes_session_id_and_records_timings():
    seen = {}

    def agent(text, session_id):
        seen.update(text=text, session_id=session_id)
        return {"text": "Top pick", "spoken": "Top pick", "status": "ok", "table": [{"Product": "X"}]}

    s = session(agent)
    turn = s.respond_to_audio(b"fake audio")
    assert seen == {"text": "a science kit for kids under thirty dollars", "session_id": s.session_id}
    assert turn.spoken_text == "Top pick" and turn.table == [{"Product": "X"}]
    assert set(turn.timings_ms) == {"asr", "agent", "tts"} and len(s.turns) == 1


def test_empty_speech_and_agent_errors_still_reply():
    def broken(text, session_id):
        raise ValueError("boom")

    s = session(broken)
    assert s.respond_to_text("   ").status == "no_speech"
    assert s.respond_to_text("hello").status == "error"


def test_agent_without_session_id():
    turn = session(lambda text: {"text": text, "spoken": text}).respond_to_text("hi")
    assert turn.reply_text == "hi"


def test_echo_and_goodbye():
    assert "You said: hi" in echo_agent("hi")["spoken"]
    assert is_goodbye("Bye!") and is_goodbye("that's all") and not is_goodbye("bye bye bunny toy")


def test_asr_config_from_env(monkeypatch):
    monkeypatch.setenv("ASR_MODEL", "base.en")
    monkeypatch.setenv("ASR_VAD", "0")
    c = ASRConfig.from_env()
    assert c.model == "base.en" and c.vad_filter is False and c.device == "auto"


def test_failed_transcription_still_replies():
    class Broken:
        def transcribe(self, audio):
            raise TypeError("open() got an unexpected keyword argument 'metadata_errors'")

    s = VoiceSession(agent=lambda text, session_id: 1 / 0, transcriber=Broken(), tts_pipeline=FakeTTS())
    turn = s.respond_to_audio(b"fake audio")
    assert turn.status == "asr_error" and "metadata_errors" in turn.reply_text
    assert turn.spoken_text.startswith("Sorry") and len(s.turns) == 1 and "asr" in turn.timings_ms


def test_decode_audio_reads_wav_as_16k_float():
    import io
    import wave

    import pytest
    pytest.importorskip("av")
    from asr.whisper import decode_audio

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:                 # 0.5 s of a 44.1 kHz tone
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100)
        w.writeframes(b"".join((int(8000 * ((i // 50) % 2 * 2 - 1))).to_bytes(2, "little", signed=True)
                               for i in range(22050)))
    buf.seek(0)
    a = decode_audio(buf)
    assert a.dtype.name == "float32" and abs(len(a) - 8000) < 400 and 0.1 < abs(a).max() <= 1.0
