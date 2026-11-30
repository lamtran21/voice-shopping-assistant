"""Browser voice chat that works from any notebook frontend (Colab, VS Code + Colab kernel, Jupyter).

    from voice.web import launch
    launch(run_agent)            # omit run_agent to use the echo stand-in

Opens a Gradio page (share=True gives a public https link, so the microphone works even when
the kernel runs remotely). Record, stop, and the reply plays automatically. Everything runs in
the kernel's machine; nothing is saved on the computer showing the page.
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from .conversation import VoiceSession, is_goodbye

log = logging.getLogger("voice")

_EXT = {"audio/wav": ".wav", "audio/x-wav": ".wav", "audio/mpeg": ".mp3", "audio/mp3": ".mp3"}


def _table_rows(table: list) -> tuple[list[str], list[list]]:
    if not table:
        return [], []
    cols = [c for c in table[0].keys() if c != "doc_id"][:6]
    return cols, [[str(r.get(c, "")) for c in cols] for r in table]


def build_app(agent=None, session_id: str | None = None, out_dir: str | None = None):
    import gradio as gr

    session = VoiceSession(agent=agent, session_id=session_id)
    out = Path(out_dir or tempfile.mkdtemp(prefix="voice_"))
    out.mkdir(parents=True, exist_ok=True)

    def _save(turn) -> str | None:
        if not turn.audio:
            return None
        p = out / f"turn_{len(session.turns)}{_EXT.get(turn.audio_mime, '.wav')}"
        p.write_bytes(turn.audio)
        return str(p)

    def _respond(turn, history):
        history = (history or []) + [
            {"role": "user", "content": turn.transcript or "(no speech heard)"},
            {"role": "assistant", "content": turn.reply_text},
        ]
        cols, rows = _table_rows(turn.table)
        t = turn.timings_ms
        info = (f"status: {turn.status} · voice: {turn.tts.get('provider')} · "
                f"asr {t.get('asr', 0)} ms · agent {t.get('agent', 0)} ms · tts {t.get('tts', 0)} ms")
        if turn.status == "fallback":   # the agent's checker rejected its answer twice: show why
            why = [t.get("summary", "") for t in turn.trace if t.get("node") == "critic"]
            if why:
                info += f" · checker: {why[-1]}"
        bye = " Conversation ended. Refresh the page to start again." if is_goodbye(turn.transcript) else ""
        return history, _save(turn), gr.update(value=rows, headers=cols or None, visible=bool(rows)), info + bye

    def on_audio(path, history):
        if not path:
            return history, None, gr.update(), "No recording received."
        return _respond(session.respond_to_audio(path), history)

    def on_text(text, history):
        if not (text or "").strip():
            return history, None, gr.update(), "", ""
        r = _respond(session.respond_to_text(text), history)
        return (*r, "")

    with gr.Blocks(title="Voice shopping assistant") as app:
        gr.Markdown("### Voice shopping assistant\nClick the mic, speak, click stop. "
                    "The reply plays automatically. Say **bye** to finish.")
        try:
            chat = gr.Chatbot(type="messages", height=360, label="Conversation")
        except TypeError:  # Gradio 6 dropped `type` (messages is the only format)
            chat = gr.Chatbot(height=360, label="Conversation")
        with gr.Row():
            mic = gr.Audio(sources=["microphone"], type="filepath", label="Talk")
            reply = gr.Audio(label="Reply", autoplay=True, interactive=False)
        typed = gr.Textbox(label="Or type instead", placeholder="e.g. a science kit for kids under $30")
        table = gr.Dataframe(label="Products", visible=False, wrap=True)
        status = gr.Markdown()

        mic.stop_recording(on_audio, [mic, chat], [chat, reply, table, status])
        typed.submit(on_text, [typed, chat], [chat, reply, table, status, typed])

    app.session = session
    return app


def launch(agent=None, session_id: str | None = None, share: bool = True, **kwargs):
    """Start the voice chat page. Returns the Gradio app (call .close() to stop it)."""
    app = build_app(agent, session_id)
    kwargs.setdefault("show_error", True)   # show the real error message in the page, not just "Error"
    app.queue().launch(share=share, inline=False, **kwargs)
    return app
