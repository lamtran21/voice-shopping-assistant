"""TTS voice pipeline for the voice shopping assistant.

Quick start:

    from tts import speak_answer
    result = speak_answer(answer_text, products=top3)   # <= ~15 s of speech
    st.audio(result.audio, format=result.mime_type)

LangGraph:

    from tts import tts_node
    graph.add_node("tts", tts_node)
"""

from .config import TTSConfig
from .integrations import langchain_llm, make_tts_node, speak_final, st_play, tts_node
from .pipeline import (TTSPipeline, TTSResult, get_pipeline, reset_pipeline, save,
                       speak_answer, synthesize_speech)
from .providers import TTSError, TTSProvider, register
from .text import clean_for_speech, make_spoken_summary

__all__ = [
    "TTSConfig", "TTSError", "TTSPipeline", "TTSProvider", "TTSResult",
    "clean_for_speech", "get_pipeline", "langchain_llm", "make_spoken_summary",
    "make_tts_node", "register", "reset_pipeline", "save", "speak_answer", "speak_final", "st_play",
    "synthesize_speech", "tts_node",
]
