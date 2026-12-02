"""One spoken turn: audio in -> transcript -> agent -> spoken reply. UI-agnostic."""

from __future__ import annotations

import inspect
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

log = logging.getLogger("voice")

Agent = Callable[..., dict]   # run_agent(text, session_id=...) -> {"text", "spoken", "table", ...}
Progress = Callable[[dict], None]

_BYE = re.compile(r"^\W*(bye|goodbye|good bye|stop|quit|exit|that's all|that is all|thanks,? bye)\W*$", re.I)


def is_goodbye(text: str) -> bool:
    return bool(_BYE.match(text or ""))


def accepts_option(agent: Agent, option: str) -> bool:
    try:
        return option in inspect.signature(agent).parameters
    except (TypeError, ValueError):
        return False


def echo_agent(text: str, session_id: str = "default", **_) -> dict:
    """Stand-in until the LangGraph agent is importable: repeats what it heard."""
    reply = f"You said: {text}. The shopping agent isn't connected yet, so I'm just repeating you."
    return {"text": reply, "spoken": reply, "table": [], "citations": {"private": [], "live": []},
            "status": "stand_in", "trace": [{"node": "echo_agent", "summary": "stand-in reply"}]}


@dataclass
class Turn:
    transcript: str
    reply_text: str
    spoken_text: str
    audio: bytes
    audio_mime: str
    status: str
    table: list = field(default_factory=list)
    citations: dict = field(default_factory=dict)
    trace: list = field(default_factory=list)
    timings_ms: dict = field(default_factory=dict)
    asr: dict = field(default_factory=dict)
    tts: dict = field(default_factory=dict)
    live_search: dict = field(default_factory=dict)
    guardrails: list = field(default_factory=list)


class VoiceSession:
    """Keeps one session_id so the agent's memory works ("a cheaper one", "the second one")."""

    def __init__(self, agent: Agent | None = None, session_id: str | None = None,
                 transcriber=None, tts_pipeline=None):
        self.agent = agent or echo_agent
        self.session_id = session_id or f"voice-{uuid.uuid4().hex[:8]}"
        self._transcriber = transcriber
        self._tts = tts_pipeline
        self.turns: list[Turn] = []

    @property
    def transcriber(self):
        if self._transcriber is None:
            from asr import get_transcriber
            self._transcriber = get_transcriber()
        return self._transcriber

    @property
    def tts(self):
        if self._tts is None:
            from tts import get_pipeline
            self._tts = get_pipeline()
        return self._tts

    def respond_to_audio(self, audio, *, on_step: Progress | None = None,
                         live_search_enabled: bool | None = None) -> Turn:
        if on_step:
            on_step({"node": "asr", "summary": "Transcribing your recording"})
        t0 = time.perf_counter()
        try:
            tr = self.transcriber.transcribe(audio)
        except Exception as e:  # keep the page working; say what failed instead of a blank "Error"
            log.exception("speech-to-text failed")
            t1 = time.perf_counter()
            msg = f"Sorry, I couldn't process that recording ({type(e).__name__}: {e}). Please try again or type instead."
            turn = self._reply(transcript="", final={"text": msg, "spoken": "Sorry, I couldn't process that recording. "
                               "Please try again or type instead.", "status": "asr_error", "table": [],
                               "citations": {}, "trace": []}, asr={"error": repr(e)}, agent_ms=0)
            turn.timings_ms["asr"] = int((t1 - t0) * 1000)
            return turn
        t1 = time.perf_counter()
        if on_step and tr.text:
            on_step({"node": "transcript", "summary": tr.text})
        turn = self.respond_to_text(tr.text, _asr=tr.to_dict(), on_step=on_step,
                                    live_search_enabled=live_search_enabled)
        turn.timings_ms["asr"] = int((t1 - t0) * 1000)
        return turn

    def respond_to_text(self, text: str, _asr: dict | None = None, *, on_step: Progress | None = None,
                        live_search_enabled: bool | None = None) -> Turn:
        text = (text or "").strip()
        t1 = time.perf_counter()
        if not text:
            final = {"text": "Sorry, I didn't catch that. Could you say it again?",
                     "status": "no_speech", "table": [], "citations": {}, "trace": []}
            final["spoken"] = final["text"]
        else:
            if on_step:
                on_step({"node": "agent", "summary": "Starting the shopping agent"})
            options = {}
            if on_step and accepts_option(self.agent, "on_step"):
                options["on_step"] = on_step
            if live_search_enabled is not None and accepts_option(self.agent, "live_search_enabled"):
                options["live_search_enabled"] = live_search_enabled
            try:
                final = self.agent(text, session_id=self.session_id, **options)
            except TypeError:  # agents that don't take session_id
                final = self.agent(text)
            except Exception as e:  # keep the conversation going
                log.exception("agent failed")
                final = {"text": f"Sorry, something went wrong on my side ({type(e).__name__}).",
                         "status": "error", "table": [], "citations": {}, "trace": []}
                final["spoken"] = "Sorry, something went wrong on my side. Please try again."
        t2 = time.perf_counter()
        if on_step:
            on_step({"node": "tts", "summary": "Preparing the spoken reply"})
        return self._reply(transcript=text, final=final, asr=_asr or {}, agent_ms=int((t2 - t1) * 1000))

    def _reply(self, transcript: str, final: dict, asr: dict, agent_ms: int) -> Turn:
        """Speak the agent's final answer and record the turn."""
        t2 = time.perf_counter()
        speech = self.tts.speak(final)
        t3 = time.perf_counter()
        turn = Turn(transcript=transcript, reply_text=final.get("text", ""), spoken_text=speech.text,
                    audio=speech.audio, audio_mime=speech.mime_type, status=final.get("status", ""),
                    table=final.get("table") or [], citations=final.get("citations") or {},
                    trace=final.get("trace") or [], asr=asr,
                    tts=speech.to_dict(), live_search=final.get("live_search") or {},
                    guardrails=final.get("guardrails") or [],
                    timings_ms={"agent": agent_ms, "tts": int((t3 - t2) * 1000)})
        self.turns.append(turn)
        log.info("turn: status=%s timings=%s", turn.status, turn.timings_ms)
        return turn
