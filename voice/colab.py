"""Talk to the assistant in Colab: browser microphone in, autoplaying audio out.

    from voice.colab import converse
    converse(run_agent)          # run_agent from PipelineNotebook.ipynb; omit to use the echo stand-in

Each turn shows a "Start talking" button. Click it, speak, click "Done". The transcript, the
reply, the comparison table and the spoken audio appear below. Say "bye" or click "End chat" to stop.
"""

from __future__ import annotations

import base64
import html

from .conversation import VoiceSession, is_goodbye

_RECORD_JS = r"""
async function recordTurn(n) {
  const box = document.createElement('div');
  box.style = 'font-family:sans-serif;margin:8px 0;padding:10px;border:1px solid #ccc;border-radius:8px';
  const label = document.createElement('div');
  label.textContent = 'Turn ' + n + ': click Start, speak, then click Done.';
  const start = document.createElement('button'); start.textContent = '🎙 Start talking';
  const done = document.createElement('button'); done.textContent = '■ Done'; done.disabled = true;
  const end = document.createElement('button'); end.textContent = 'End chat';
  for (const b of [start, done, end]) { b.style = 'margin:6px 6px 0 0;padding:6px 12px;font-size:14px'; }
  box.append(label, start, done, end);
  document.querySelector('#output-area').appendChild(box);
  return await new Promise((resolve) => {
    end.onclick = () => { box.remove(); resolve('END'); };
    start.onclick = async () => {
      let stream;
      try { stream = await navigator.mediaDevices.getUserMedia({audio: true}); }
      catch (e) { label.textContent = 'Microphone blocked: allow it in the browser and run the cell again.'; resolve('ERR:' + e); return; }
      const rec = new MediaRecorder(stream); const chunks = [];
      rec.ondataavailable = (e) => chunks.push(e.data);
      rec.onstop = () => {
        stream.getTracks().forEach(t => t.stop());
        const reader = new FileReader();
        reader.onloadend = () => { box.remove(); resolve(reader.result.split(',')[1]); };
        reader.readAsDataURL(new Blob(chunks, {type: rec.mimeType}));
      };
      rec.start(); start.disabled = true; done.disabled = false; label.textContent = 'Listening... click Done when you finish.';
      done.onclick = () => { label.textContent = 'Thinking...'; done.disabled = true; rec.stop(); };
    };
  });
}
"""


def record_from_browser(turn_number: int = 1) -> bytes | None:
    """Show Start/Done buttons in the cell output; return the recorded audio bytes (webm/ogg), or None to end."""
    from google.colab import output

    result = output.eval_js(_RECORD_JS + f"\nrecordTurn({int(turn_number)})", timeout_sec=600)
    if result == "END" or not result:
        return None
    if isinstance(result, str) and result.startswith("ERR:"):
        raise RuntimeError(result[4:])
    return base64.b64decode(result)


def show_turn(turn) -> None:
    from IPython.display import HTML, Audio, display

    rows = ""
    for r in turn.table[:5]:
        price = r.get("Price")
        rows += (f"<tr><td>{html.escape(str(r.get('Product', ''))[:70])}</td>"
                 f"<td>{'' if price is None else f'${price:.2f}'}</td>"
                 f"<td><code>{html.escape(str(r.get('Citation', '')))}</code></td></tr>")
    table = (f"<table style='margin-top:6px'><tr><th>Product</th><th>Price</th><th>Citation</th></tr>{rows}</table>"
             if rows else "")
    t = turn.timings_ms
    display(HTML(
        f"<div style='font-family:sans-serif;margin:6px 0'>"
        f"<b>🧑 You:</b> {html.escape(turn.transcript or '(nothing heard)')}<br>"
        f"<b>🤖 Assistant:</b> {html.escape(turn.reply_text)}{table}"
        f"<div style='color:#888;font-size:12px'>status={html.escape(turn.status)} · "
        f"asr {t.get('asr', 0)} ms · agent {t.get('agent', 0)} ms · tts {t.get('tts', 0)} ms · "
        f"voice: {html.escape(str(turn.tts.get('provider')))}</div></div>"))
    display(Audio(data=turn.audio, autoplay=True))


def converse(agent=None, session_id: str | None = None, max_turns: int = 20) -> VoiceSession:
    """Back-and-forth voice chat in a Colab cell. Returns the session (session.turns has every turn)."""
    session = VoiceSession(agent=agent, session_id=session_id)
    print(f"Voice chat started (session {session.session_id}). Loading speech models on first turn...")
    for n in range(1, max_turns + 1):
        audio = record_from_browser(n)
        if audio is None:
            break
        turn = session.respond_to_audio(audio)
        show_turn(turn)
        if is_goodbye(turn.transcript):
            break
    print("Voice chat ended.")
    return session
