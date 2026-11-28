# TTS voice pipeline

Turns the agent's answer into a short spoken reply (about 15 seconds or less) and returns playable audio for the UI.
Fragment-based: the whole reply is synthesized at once, then played (Record → Transcribe → Process → **Synthesize → Play**).

```
run_agent(...)["final"]  ──►  spoken summary  ──►  chunks  ──►  provider chain  ──►  audio (mp3/wav)
   {"spoken", "text",          clean + cut to       ≤ provider     openai → pyttsx3      + TTSResult
    "table", ...}              ≤ 40 words (15 s)    char limit     → silent              (provider, text,
                                                                   cache · retries ·      seconds, cached,
                                                                   timeout · fallback     latency, errors)
```

## Quick start

```bash
pip install -r requirements.txt          # adds openai; pyttsx3 is optional (offline voice)
cp .env.example .env                     # set OPENAI_API_KEY (or leave it empty for the offline voice)
python -m tts "My top pick is the Snap Circuits Junior kit at **\$29.99** [27dafe72]."
# -> tts_out.mp3  provider=openai  ~5.6s  cached=False
pytest tests/test_tts.py                 # 27 offline tests, no keys or network
```

## Using it

**From the UI (Streamlit).** `run_agent` returns the `final` dict, so pass it straight in:

```python
from tts import speak_final, st_play

result = run_agent(transcript, session_id=st.session_state.sid)
tts = speak_final(result)                # uses result["spoken"], cleans it, keeps it ≤ 15 s
st_play(tts)                             # st.audio(...) plus a "provider · ~6s · cached" caption
# or by hand: st.audio(tts.audio, format=tts.mime_type, autoplay=True)
```

**As a LangGraph node.** Add `tts: dict` to `AgentState`, then send the three end nodes through `tts`:

```python
from tts import make_tts_node

g.add_node("tts", make_tts_node(log_event=log_event))   # log_event: the notebook's logger
g.add_edge("refuse", "tts"); g.add_edge("no_results", "tts"); g.add_edge("finalize", "tts")
g.add_edge("tts", END)                                   # instead of refuse/no_results/finalize -> END
```

The node reads `state["final"]` and writes `state["tts"]` (provider, spoken text, estimated seconds, cache hit,
latency, fallback errors, `audio_path`) and one `trace` step, so TTS shows in the agent execution panel and in
`agent_log.jsonl`. Audio bytes are written to a file and not put in the state, so the JSON log stays small.

**Any other text.** `speak_answer(text_or_dict, products=None, llm=None)` summarizes then speaks;
`synthesize_speech(text)` reads text in full (cleaned, not shortened).

Every call returns a `TTSResult`: `audio`, `audio_format`, `mime_type`, `provider`, `text` (exactly what was said),
`est_seconds`, `cached`, `latency_ms`, `chunks`, `errors`, `path`, `ok`, and `to_dict()` for logs and ProofAgent.

## The spoken summary

The screen shows the full answer, table and citations. The voice only says the gist, so it:

1. Takes the graph's `spoken` field (the answerer writes it, ≤ 35 words, and finalize adds the live-price note).
   If it's missing, uses the written answer, and if that's missing too, builds one from the table rows
   ("I found 3 options... My top pick is X, with a price of 12 dollars 49... Details and sources are on screen.").
2. Removes what shouldn't be read aloud: markdown, headings, tables, code, links and URLs, emoji, and citation
   markers like `[27dafe72]`, `[doc_…]`, `[1]`, `【2】` and `(source: rag.search)`.
3. Rewrites things TTS engines read badly: `$12.49` → "12 dollars 49", `/oz` → "per ounce", `4.6 ★` → "4.6 stars".
4. Keeps whole sentences up to the word budget: `TTS_MAX_SECONDS × TTS_WORDS_PER_MINUTE / 60`
   (15 s × 160 wpm = 40 words). It cuts at a sentence end, so the reply never stops mid-word.

Optional LLM summary: pass `llm=` (any `str -> str` function; `langchain_llm(get_llm("tts"))` wraps the notebook's
model factory). Its output is cleaned and trimmed the same way, and if the call fails the rule-based summary is used.

## Providers

Set `TTS_PROVIDER` and `TTS_FALLBACK_PROVIDERS`. Providers that can't run (no key, package missing) are skipped,
and `silent` is always appended last so the app never crashes on a voice failure.

| Provider | Needs | Notes |
|---|---|---|
| `openai` (default) | `OPENAI_API_KEY`, `openai` package | `gpt-4o-mini-tts` with style `instructions`; `tts-1` / `tts-1-hd` also work. 4,000 chars per request. |
| `elevenlabs` | `ELEVENLABS_API_KEY` | Plain HTTPS, no package. mp3 only. |
| `pyttsx3` | `pip install pyttsx3` (Linux: `apt install espeak-ng`) | Offline OS voice, WAV. Lower quality; keeps the demo talking with no network. |
| `silent` | nothing | 0.5 s of silence; `result.ok` is False so the UI can say "voice unavailable". |

Add a provider: subclass `tts.TTSProvider` (`name`, `max_chars`, `formats`, `synthesize(text, fmt) -> bytes`) and call
`tts.register("name", MyProvider)`.

## Reliability

- **Timeouts:** `TTS_TIMEOUT_S` per request (default 20 s).
- **Retries:** `TTS_MAX_RETRIES` (2) with exponential backoff from `TTS_BACKOFF_S` (0.5 s, then 1 s). Bad requests
  and auth errors are not retried; they go straight to the next provider.
- **Fallback:** on failure the next provider in the chain is tried; `result.errors` lists what failed.
- **Chunking:** text over a provider's limit is split at sentence (then word) boundaries and the audio joined
  (WAV is re-muxed; MP3 frames are appended).
- **Cache:** audio is stored in `TTS_CACHE_DIR` (`.cache/tts/`), keyed by provider, model, voice, speed, format and
  text, written atomically. Repeated demo questions play instantly and cost nothing. `TTS_CACHE_ENABLED=0` turns it off.
- **Logging:** the `tts` logger records provider, cache hit, chunks, words, estimated seconds, latency and the first
  80 characters of the text. API keys are never logged.

## Settings (`.env`)

| Variable | Default | |
|---|---|---|
| `TTS_PROVIDER` | `openai` | `openai`, `elevenlabs`, `pyttsx3`, `silent` |
| `TTS_FALLBACK_PROVIDERS` | `pyttsx3,silent` | comma separated, tried in order |
| `TTS_FORMAT` | `mp3` | `mp3` or `wav` (providers that can't do it use their own) |
| `TTS_SPEED` | `1.0` | also scales the word budget |
| `TTS_MAX_SECONDS` / `TTS_WORDS_PER_MINUTE` | `15` / `160` | spoken summary budget |
| `TTS_TIMEOUT_S` / `TTS_MAX_RETRIES` / `TTS_BACKOFF_S` | `20` / `2` / `0.5` | |
| `TTS_CACHE_ENABLED` / `TTS_CACHE_DIR` | `1` / `.cache/tts` | |
| `OPENAI_TTS_MODEL` / `OPENAI_TTS_VOICE` / `OPENAI_TTS_INSTRUCTIONS` | `gpt-4o-mini-tts` / `alloy` / friendly assistant | |
| `ELEVENLABS_VOICE_ID` / `ELEVENLABS_MODEL` | Rachel / `eleven_flash_v2_5` | |
| `PYTTSX3_RATE` | `175` | words per minute for the offline voice |

## Prompt disclosure

| Prompt | Where | Used by |
|---|---|---|
| `OPENAI_TTS_INSTRUCTIONS` (voice style: "Speak like a friendly, upbeat shopping assistant. Clear and natural pace.") | `tts/config.py` | `tts` node → OpenAI TTS, only for `gpt-4o-*` TTS models |
| `SUMMARY_PROMPT` (spoken-summary rewrite, ≤ N words, no markdown/IDs/URLs, only facts from the answer) | `tts/text.py` | `tts` node, only when an `llm` is passed. Off by default: the answerer's `spoken_summary` is used instead. |

## Safety

- Speaks only text the answerer and critic already produced (or a template of table values), so the voice can't
  add product claims that aren't on screen. An LLM summary is limited to facts in the answer and is trimmed after.
- Refusals and clarifying questions are spoken as written.
- Keys come from env vars / Colab Secrets only and are never logged or cached.

## Evaluation hooks (ProofAgent)

`state["tts"]` / `TTSResult.to_dict()` gives the TTS stage's evidence for each scenario: what was spoken, how long
(`est_seconds` ≤ 15), which provider, fallbacks hit and latency. Useful checks: spoken text contains no doc IDs or
URLs, mentions the top product from `table`, stays under 15 s, and `ok` is true. Set `TTS_PROVIDER=silent` for
fast, free evaluation runs that still exercise the stage.
