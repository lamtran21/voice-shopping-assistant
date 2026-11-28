"""Glue for the LangGraph graph and the Streamlit UI.

Both are optional imports: this module works without langgraph or streamlit
installed, so tests and the CLI don't need them.

Graph contract (matches `Agentic RAG + LangGraph/PipelineNotebook.ipynb`):
  reads  state["final"]  -> {"text", "spoken", "table", "citations", "status"}
  writes state["tts"]    -> TTSResult.to_dict() plus "audio_path"
         state["trace"]  -> [{"node": "tts", "summary": ...}]   (operator.add list)
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Mapping

from .pipeline import TTSResult, get_pipeline, save

log = logging.getLogger("tts")


def make_tts_node(source_key: str = "final", output_key: str = "tts",
                  include_audio: bool = False, out_dir: str | Path = ".cache/tts/out",
                  llm: Callable[[str], str] | None = None,
                  log_event: Callable[[str, dict], None] | None = None):
    """Build a LangGraph node: `g.add_node("tts", make_tts_node(log_event=log_event))`.

    Audio bytes are not put in the state (it is logged to JSON); the node writes
    a file and stores its path. Set include_audio=True to also get base64.
    """

    def tts_node(state: Mapping[str, Any]) -> dict[str, Any]:
        source = state.get(source_key)
        if source is None:  # fall back to the raw answerer output
            source = state.get("answer")
        if hasattr(source, "content"):  # a LangChain AIMessage
            source = source.content
        result = get_pipeline().speak(source, llm=llm)

        path = result.path
        if not path:  # cache disabled: still give the UI a file to play
            out = Path(out_dir) / f"{abs(hash((result.provider, result.text))):x}.{result.audio_format}"
            path = str(save(result, out))

        info = result.to_dict(include_audio=include_audio)
        info["audio_path"] = path
        summary = (f"provider={result.provider} ~{result.est_seconds:.1f}s "
                   f"cached={result.cached} {result.latency_ms}ms")
        if result.errors:
            summary += f" fallbacks={len(result.errors)}"
        if log_event:
            log_event("tts", {k: v for k, v in info.items() if k != "audio_b64"})
            log_event("node", {"node": "tts", "summary": summary})
        return {output_key: info, "trace": [{"node": "tts", "summary": summary}]}

    return tts_node


#: Ready-made node with default keys.
tts_node = make_tts_node()


def speak_final(final: Mapping[str, Any], llm: Callable[[str], str] | None = None) -> TTSResult:
    """For the UI: turn run_agent(...)'s return value into audio."""
    return get_pipeline().speak(final, llm=llm)


def langchain_llm(model) -> Callable[[str], str]:
    """Wrap any LangChain chat model (OpenAI, Claude, Ollama...) for spoken summaries.

        speak_answer(answer, llm=langchain_llm(get_llm("tts")))
    """

    def call(prompt: str) -> str:
        out = model.invoke(prompt)
        return getattr(out, "content", str(out))

    return call


def st_play(result: TTSResult, autoplay: bool = True, show_text: bool = True) -> None:
    """Play a TTSResult in Streamlit with a small caption."""
    import streamlit as st

    st.audio(result.audio, format=result.mime_type, autoplay=autoplay)
    if show_text:
        badge = "cached" if result.cached else f"{result.latency_ms} ms"
        st.caption(f"🔊 {result.provider} · ~{result.est_seconds:.0f}s · {badge}")
    if not result.ok:
        st.warning("Voice output is unavailable right now. The answer is shown on screen.")
