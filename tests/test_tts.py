"""Offline tests for the TTS pipeline. No network, no API keys."""

import io
import wave

import pytest

from tts import TTSConfig, TTSError, TTSPipeline, TTSProvider, make_tts_node
from tts import pipeline as pipeline_mod
from tts.audio import join_audio
from tts.providers.silent_provider import silent_wav
from tts.text import (chunk_text, clean_for_speech, estimate_seconds, make_spoken_summary,
                      summary_from_products)

ANSWER_MD = """## Top picks

Here are three options that fit your budget. My top recommendation is **Better Life
Stainless Steel Cleaner** [doc_B00F3J6V0Y], with plant-based surfactants and a 4.6 ★
rating at $12.49 (source: rag.search). It beat two alternatives on price per oz.
See https://www.amazon.com/dp/B00F3J6V0Y for details [1][2].

| Product | Price | Rating | Citation |
|---|---|---|---|
| Better Life | $12.49 | 4.6 | doc_B00F3J6V0Y |
| Method | $5.99 | 4.4 | doc_B0045HXYZ1 |

- Cheapest: Method at $5.99
- Highest rated: Better Life

Would you like the most affordable or the highest-rated option?
"""


class FakeProvider(TTSProvider):
    formats = ("wav",)

    def __init__(self, config, name="fake", fail_times=0, retryable=True, max_chars=4000):
        super().__init__(config)
        self.name = name
        self.fail_times = fail_times
        self.retryable = retryable
        self.max_chars = max_chars
        self.calls = []

    def synthesize(self, text, audio_format):
        self.calls.append(text)
        if len(self.calls) <= self.fail_times:
            raise TTSError("boom", retryable=self.retryable)
        return silent_wav(0.25)


@pytest.fixture
def cfg(tmp_path):
    return TTSConfig(cache_dir=tmp_path / "cache", max_retries=2, backoff_s=0, audio_format="wav")


# --- text ---------------------------------------------------------------

def test_clean_strips_markdown_tables_citations_urls():
    out = clean_for_speech(ANSWER_MD)
    for bad in ("|", "**", "##", "doc_", "[", "http", "amazon.com", "source:", "★"):
        assert bad not in out, (bad, out)
    assert "Better Life Stainless Steel Cleaner" in out
    assert "12 dollars 49" in out
    assert "4.6 star rating" in out
    assert "Top picks" not in out
    assert "per ounce" in out


def test_summary_fits_15_seconds():
    s = make_spoken_summary(ANSWER_MD, max_words=40)
    assert len(s.split()) <= 40
    assert estimate_seconds(s, 160) <= 15
    assert s.endswith((".", "?", "!"))
    assert "Better Life" in s


def test_summary_trims_runaway_llm():
    long = "This is a sentence that goes on. " * 40
    s = make_spoken_summary("answer", max_words=30, llm=lambda p: long)
    assert len(s.split()) <= 30


def test_summary_llm_failure_falls_back():
    def broken(prompt):
        raise RuntimeError("llm down")
    s = make_spoken_summary("The best pick is Brand X. It costs $9.", llm=broken)
    assert "Brand X" in s


def test_summary_prompt_contains_rules_and_answer():
    seen = {}
    make_spoken_summary("Pick Brand X.", max_words=33, llm=lambda p: seen.setdefault("p", p) and "Ok.")
    assert "33 words" in seen["p"] and "Pick Brand X." in seen["p"]


def test_summary_from_products_template():
    products = [
        {"title": "Brand X Steel-Safe Eco Cleaner", "price": 12.49, "rating": 4.6,
         "reason": "It uses plant-based surfactants"},
        {"title": "Alt One", "price": 9.99, "rating": 4.2},
        {"title": "Alt Two", "price": 14.0, "rating": 4.4},
    ]
    s = make_spoken_summary(None, products=products, max_words=45)
    assert "3 options" in s and "Brand X" in s and "12 dollars 49" in s
    assert "2 alternatives" in s and "on screen" in s
    assert len(s.split()) <= 45


def test_summary_from_dict_answer_and_empty_products():
    assert "couldn't find" in summary_from_products([])
    s = make_spoken_summary({"answer": "**Brand Y** is best [doc_1]."})
    assert s == "Brand Y is best."


def test_empty_answer_has_fallback_sentence():
    assert make_spoken_summary("") .startswith("Sorry")
    assert make_spoken_summary(None).startswith("Sorry")


def test_chunk_text_respects_limit():
    text = ("Sentence number one is here. " * 50) + ("x" * 120)
    chunks = chunk_text(text, 100)
    assert all(len(c) <= 100 for c in chunks)
    assert "".join(chunks).replace(" ", "") == text.replace(" ", "")


# --- pipeline -----------------------------------------------------------

def test_retry_then_success(cfg):
    p = FakeProvider(cfg, fail_times=2)
    r = TTSPipeline(cfg, providers=[p]).synthesize("Hello there.")
    assert r.provider == "fake" and len(p.calls) == 3 and r.ok


def test_non_retryable_goes_to_fallback(cfg):
    bad = FakeProvider(cfg, name="bad", fail_times=99, retryable=False)
    good = FakeProvider(cfg, name="good")
    r = TTSPipeline(cfg, providers=[bad, good]).synthesize("Hello.")
    assert len(bad.calls) == 1
    assert r.provider == "good"
    assert r.errors and r.errors[0].startswith("bad:")


def test_retries_exhausted_then_fallback(cfg):
    bad = FakeProvider(cfg, name="bad", fail_times=99)
    good = FakeProvider(cfg, name="good")
    r = TTSPipeline(cfg, providers=[bad, good]).synthesize("Hello.")
    assert len(bad.calls) == 3 and r.provider == "good"


def test_backoff_is_exponential(cfg):
    cfg.backoff_s = 1.0
    sleeps = []
    p = FakeProvider(cfg, fail_times=2)
    TTSPipeline(cfg, providers=[p], sleep=sleeps.append).synthesize("Hi.")
    assert sleeps == [1.0, 2.0]


def test_all_fail_raises_with_injected_providers(cfg):
    bad = FakeProvider(cfg, fail_times=99, retryable=False)
    with pytest.raises(TTSError):
        TTSPipeline(cfg, providers=[bad]).synthesize("Hi.")


def test_cache_hit_skips_provider(cfg):
    p = FakeProvider(cfg)
    pipe = TTSPipeline(cfg, providers=[p])
    first = pipe.synthesize("Cache me.")
    second = pipe.synthesize("Cache me.")
    assert not first.cached and second.cached
    assert len(p.calls) == 1 and second.audio == first.audio and second.path


def test_cache_disabled(cfg):
    cfg.cache_enabled = False
    p = FakeProvider(cfg)
    pipe = TTSPipeline(cfg, providers=[p])
    pipe.synthesize("x."); pipe.synthesize("x.")
    assert len(p.calls) == 2


def test_long_text_is_chunked_and_joined(cfg):
    p = FakeProvider(cfg, max_chars=50)
    r = TTSPipeline(cfg, providers=[p]).synthesize("This is a sentence. " * 20)
    assert r.chunks == len(p.calls) > 1
    with wave.open(io.BytesIO(r.audio)) as w:
        assert abs(w.getnframes() / w.getframerate() - 0.25 * r.chunks) < 0.01


def test_default_chain_ends_in_silent(cfg, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    cfg.provider, cfg.fallbacks = "openai", ["elevenlabs"]
    pipe = TTSPipeline(cfg)
    names = [p.name for p in pipe.providers()]
    assert names[-1] == "silent" and "openai" not in names
    r = pipe.speak(ANSWER_MD)
    assert r.provider == "silent" and not r.ok and r.audio[:4] == b"RIFF"


def test_unknown_provider_is_skipped(cfg):
    cfg.provider, cfg.fallbacks = "nope", []
    assert [p.name for p in TTSPipeline(cfg).providers()] == ["silent"]


def test_speak_respects_budget(cfg):
    cfg.max_seconds = 6
    r = TTSPipeline(cfg, providers=[FakeProvider(cfg)]).speak(ANSWER_MD)
    assert len(r.text.split()) <= cfg.max_words == 16


def test_join_wav():
    joined = join_audio([silent_wav(0.1), silent_wav(0.2)], "wav")
    with wave.open(io.BytesIO(joined)) as w:
        assert abs(w.getnframes() / w.getframerate() - 0.3) < 0.01


# --- config & integrations ---------------------------------------------

def test_config_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("TTS_PROVIDER", "ElevenLabs")
    monkeypatch.setenv("TTS_FALLBACK_PROVIDERS", "pyttsx3, silent,elevenlabs")
    monkeypatch.setenv("TTS_MAX_SECONDS", "12")
    monkeypatch.setenv("TTS_CACHE_DIR", str(tmp_path))
    c = TTSConfig.from_env()
    assert c.provider_chain == ["elevenlabs", "pyttsx3", "silent"]
    assert c.max_words == 32 and c.cache_dir == tmp_path


FINAL = {  # shape of run_agent(...) / state["final"] in PipelineNotebook.ipynb
    "text": "I recommend the **Snap Circuits Jr.** [27dafe72] at $29.99 ...",
    "spoken": "My top pick is Snap Circuits Junior at 29 dollars 99. "
              "I compared it with two other science kits. Details are on screen. "
              "Live check: Snap Circuits Junior is about 31 dollars now.",
    "table": [{"Product": "Snap Circuits Jr. SC-100 Electronics Exploration Kit, Over 100 Projects",
               "Price": 29.99, "Citation": "27dafe72"}],
    "citations": {"private": ["27dafe72"], "live": []},
    "status": "ok",
}


def test_speak_uses_graph_spoken_field(cfg):
    r = TTSPipeline(cfg, providers=[FakeProvider(cfg)]).speak(FINAL)
    assert r.text.startswith("My top pick is Snap Circuits Junior")
    assert "27dafe72" not in clean_for_speech("Kit A [27dafe72] or Kit B [27dafe72, 9b1c04aa1].")
    assert clean_for_speech("Pick [idea] or [Kit]") == "Pick [idea] or [Kit]"
    assert "27dafe72" not in r.text and len(r.text.split()) <= cfg.max_words


def test_speak_table_rows_when_no_spoken_text(cfg):
    final = {**FINAL, "spoken": "", "text": ""}
    r = TTSPipeline(cfg, providers=[FakeProvider(cfg)]).speak(final)
    assert "Snap Circuits Jr. SC-100 Electronics Exploration Kit" in r.text
    assert "Over 100 Projects" not in r.text and "29 dollars 99" in r.text


def test_tts_node_reads_state_and_returns_update(cfg, monkeypatch, tmp_path):
    pipe = TTSPipeline(cfg, providers=[FakeProvider(cfg)])
    monkeypatch.setattr(pipeline_mod, "_default", pipe)
    events = []
    node = make_tts_node(log_event=lambda k, p: events.append(k))
    update = node({"final": FINAL, "user_query": "science kit under 30"})
    assert set(update) == {"tts", "trace"}
    assert update["tts"]["provider"] == "fake" and update["tts"]["mime_type"] == "audio/wav"
    assert update["tts"]["audio_path"] and "audio_b64" not in update["tts"]
    assert update["trace"][0]["node"] == "tts" and events == ["tts", "node"]


def test_tts_node_in_langgraph(cfg, monkeypatch):
    """Runs the node inside a real StateGraph shaped like the notebook's AgentState."""
    langgraph = pytest.importorskip("langgraph.graph")
    import operator
    from typing import Annotated, TypedDict

    class AgentState(TypedDict, total=False):
        user_query: str
        final: dict
        tts: dict
        trace: Annotated[list, operator.add]

    monkeypatch.setattr(pipeline_mod, "_default", TTSPipeline(cfg, providers=[FakeProvider(cfg)]))
    g = langgraph.StateGraph(AgentState)
    g.add_node("finalize", lambda s: {"final": FINAL, "trace": [{"node": "finalize", "summary": "ok"}]})
    g.add_node("tts", make_tts_node())
    g.add_edge(langgraph.START, "finalize")
    g.add_edge("finalize", "tts")
    g.add_edge("tts", langgraph.END)
    out = g.compile().invoke({"user_query": "q", "trace": []})
    assert [t["node"] for t in out["trace"]] == ["finalize", "tts"]
    assert out["tts"]["ok"] and out["tts"]["text"].startswith("My top pick")


def test_openai_provider_builds_request(cfg, monkeypatch):
    """Checks the OpenAI call shape with a stub `openai` module (no network)."""
    import sys
    import types

    seen = {}

    class _Resp:
        def read(self):
            return b"ID3fake-mp3"

    class _Speech:
        def create(self, **kw):
            seen.update(kw)
            return _Resp()

    class _Client:
        def __init__(self, timeout, max_retries):
            seen["timeout"], seen["max_retries"] = timeout, max_retries
            self.audio = types.SimpleNamespace(speech=_Speech())

    fake = types.ModuleType("openai")
    fake.OpenAI = _Client
    for n in ("AuthenticationError", "PermissionDeniedError", "BadRequestError"):
        setattr(fake, n, type(n, (Exception,), {}))
    monkeypatch.setitem(sys.modules, "openai", fake)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    from tts.providers import get_provider
    cfg.audio_format = "mp3"
    p = get_provider("openai", cfg)
    assert p.is_available()
    r = TTSPipeline(cfg, providers=[p]).synthesize("Hello shopper.")
    assert r.audio == b"ID3fake-mp3" and r.mime_type == "audio/mpeg"
    assert seen["model"] == "gpt-4o-mini-tts" and seen["voice"] == "alloy"
    assert seen["response_format"] == "mp3" and "instructions" in seen
    assert seen["timeout"] == cfg.timeout_s and seen["max_retries"] == 0


def test_pyttsx3_converts_macos_aiff(cfg, monkeypatch):
    """macOS pyttsx3 writes AIFF into a .wav path; the provider must hand back real WAV."""
    import sys
    import types

    from tts.providers import pyttsx3_provider as mod

    class _Engine:
        def setProperty(self, *a): pass
        def save_to_file(self, text, path):
            open(path, "wb").write(b"FORM\x00\x00\x00\x00AIFCfake")
        def runAndWait(self): pass
        def stop(self): pass

    monkeypatch.setitem(sys.modules, "pyttsx3", types.SimpleNamespace(init=lambda: _Engine()))
    monkeypatch.setattr(mod.shutil, "which", lambda name: None)   # hide macOS `say`: test the engine path
    converted = []
    monkeypatch.setattr(mod, "aiff_to_wav", lambda path, timeout: converted.append(path) or silent_wav(0.1))
    data = mod.Pyttsx3TTSProvider(cfg).synthesize("Hi.", "wav")
    assert data[:4] == b"RIFF" and converted


def test_xtts_is_default_and_calls_coqui_api(cfg, monkeypatch):
    """XTTS provider with a stub `TTS.api` module (no 2 GB model download)."""
    import sys
    import types

    from tts.providers import xtts_provider as mod

    calls = {}

    class _FakeTTS:
        def __init__(self, model_name, progress_bar):
            calls["model"] = model_name

        def to(self, device):
            calls["device"] = device
            return self

        def tts_to_file(self, text, file_path, **kw):
            calls.update(kw, text=text)
            open(file_path, "wb").write(silent_wav(0.2))

    api = types.ModuleType("TTS.api")
    api.TTS = _FakeTTS
    pkg = types.ModuleType("TTS")
    pkg.api = api
    monkeypatch.setitem(sys.modules, "TTS", pkg)
    monkeypatch.setitem(sys.modules, "TTS.api", api)
    monkeypatch.setattr(mod, "_MODEL", None)
    monkeypatch.delenv("TTS_PROVIDER", raising=False)
    assert TTSConfig.from_env().provider == "xtts"

    # No GPU: XTTS is skipped so nothing heavy runs on a laptop.
    cfg.provider, cfg.fallbacks, cfg.xtts_device = "xtts", ["silent"], "cpu"
    assert [p.name for p in TTSPipeline(cfg).providers()] == ["silent"]

    cfg.xtts_require_gpu = False
    pipe = TTSPipeline(cfg)
    assert [p.name for p in pipe.providers()] == ["xtts", "silent"]
    r = pipe.speak(FINAL)
    assert r.provider == "xtts" and r.ok and r.audio_format == "wav"
    assert calls["model"].endswith("xtts_v2") and calls["device"] == "cpu"
    assert calls["speaker"] == "Ana Florence" and calls["language"] == "en"
    assert "27dafe72" not in calls["text"]

    cfg.xtts_speaker_wav = "/tmp/my_voice.wav"  # voice cloning swaps speaker for speaker_wav
    calls.clear()
    TTSPipeline(cfg).synthesize("Different text.")
    assert calls["speaker_wav"] == "/tmp/my_voice.wav" and "speaker" not in calls


def test_edge_streams_mp3(cfg, monkeypatch):
    """Edge TTS provider with a stub `edge_tts` module (no network)."""
    import sys
    import types

    seen = {}

    class _Communicate:
        def __init__(self, text, voice, **kw):
            seen.update(kw, text=text, voice=voice)

        async def stream(self):
            yield {"type": "WordBoundary"}
            yield {"type": "audio", "data": b"ID3"}
            yield {"type": "audio", "data": b"-mp3"}

    monkeypatch.setitem(sys.modules, "edge_tts", types.SimpleNamespace(Communicate=_Communicate))
    cfg.provider, cfg.fallbacks, cfg.audio_format, cfg.speed = "edge", ["silent"], "mp3", 1.1
    r = TTSPipeline(cfg).speak(FINAL)
    assert r.provider == "edge" and r.audio == b"ID3-mp3" and r.mime_type == "audio/mpeg"
    assert seen["voice"] == "en-US-AriaNeural" and seen["rate"] == "+10%"
    assert "27dafe72" not in seen["text"]


def test_edge_network_error_falls_back(cfg, monkeypatch):
    import sys
    import types

    class _Communicate:
        def __init__(self, *a, **kw): pass

        async def stream(self):
            raise OSError("Cannot connect to host speech.platform.bing.com")
            yield  # pragma: no cover

    monkeypatch.setitem(sys.modules, "edge_tts", types.SimpleNamespace(Communicate=_Communicate))
    cfg.provider, cfg.fallbacks = "edge", ["silent"]
    r = TTSPipeline(cfg).synthesize("Hello.")
    assert r.provider == "silent" and "edge" in r.errors[0]
