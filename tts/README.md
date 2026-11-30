# TTS voice pipeline

Turns the agent's answer into a short spoken reply (about 15 seconds or less) and returns playable audio for the UI.
Fragment-based: the whole reply is synthesized at once, then played (Record → Transcribe → Process → **Synthesize → Play**).

```
run_agent(...)["final"]  ──►  spoken summary  ──►  chunks  ──►  provider chain  ──►  audio (wav)
   {"spoken", "text",          clean + cut to       ≤ provider     xtts → pyttsx3        + TTSResult
    "table", ...}              ≤ 40 words (15 s)    char limit     → silent              (provider, text,
                                                                   cache · retries ·      seconds, cached,
                                                                   timeout · fallback     latency, errors)
```

## Quick start

No API key needed. The default voice is **Coqui XTTS-v2**, an open-weight neural model that runs **only in Colab**
on the team's GPU runtime. Nothing heavy is installed or run on a laptop: without a CUDA GPU, XTTS is skipped and the
computer's built-in voice (pyttsx3) speaks instead.

**In Colab** (T4 GPU), add one cell after the repo clone:

```python
!pip install -q "coqui-tts>=0.27" pyttsx3      # Colab already has PyTorch
import os, sys; os.environ["COQUI_TOS_AGREED"] = "1"  # accept the XTTS-v2 license (see below)
sys.path.insert(0, "/content/voice-shopping-assistant")  # where the README's clone cell puts the repo
from tts.providers.xtts_provider import preload
preload()                                        # downloads ~2 GB once per runtime, then loads to the GPU
```

**On a laptop:**

```bash
pip install -r requirements.txt          # pyttsx3 (local voice) and pytest; no XTTS, no PyTorch
python -m tts "My top pick is the Snap Circuits Junior kit at **\$29.99** [27dafe72]."
# -> tts_out.wav  provider=pyttsx3  ~5.6s  (no GPU here, so XTTS is skipped)
pytest tests/test_tts.py                 # offline tests, no keys, no downloads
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
| `xtts` (default, alias `coqui`) | Colab GPU, `pip install coqui-tts` | Coqui XTTS-v2, open-weight neural voice, free, no key. ~2 GB model, 24 kHz WAV. Skipped without a CUDA GPU (`XTTS_REQUIRE_GPU=1`). Built-in voice `XTTS_SPEAKER` (default "Ana Florence") or clone one from a 6 to 30 s clip with `XTTS_SPEAKER_WAV`. |
| `edge` (optional) | `pip install edge-tts`, internet | Free Microsoft neural voices, no key, no download, MP3. `EDGE_TTS_VOICE` (default `en-US-AriaNeural`). Unofficial API, so it could change without notice. |
| `openai` (optional) | `OPENAI_API_KEY`, `pip install openai` | `gpt-4o-mini-tts` with style `instructions`; `tts-1` / `tts-1-hd` also work. 4,000 chars per request. |
| `elevenlabs` | `ELEVENLABS_API_KEY` | Plain HTTPS, no package. mp3 only. |
| `pyttsx3` (fallback) | `pip install pyttsx3` (Linux: `apt install espeak-ng`) | The OS voice (macOS, Windows SAPI5, Linux eSpeak), WAV. Robotic but instant; used on laptops (no GPU) and if XTTS fails. macOS AIFF output is converted to WAV with `afconvert`. |
| `silent` | nothing | 0.5 s of silence; `result.ok` is False so the UI can say "voice unavailable". |

Add a provider: subclass `tts.TTSProvider` (`name`, `max_chars`, `formats`, `synthesize(text, fmt) -> bytes`) and call
`tts.register("name", MyProvider)`.

### About XTTS-v2

Not in `requirements.txt`, so a laptop install never pulls PyTorch or the model; only the Colab cell above installs it.

- **Download and disk:** the first call downloads about 2 GB of weights into the Coqui cache
  (`~/Library/Application Support/tts` on macOS, `~/.local/share/tts` on Linux; `TTS_HOME` moves it). Later runs
  load from disk in several seconds; the model then stays in memory for the whole process. A new Colab runtime
  downloads it again.
- **Speed:** on a Colab T4 a 15 s reply usually takes a few seconds (not yet measured for this repo). On a CPU it
  would be much slower, which is why `XTTS_REQUIRE_GPU=1` skips it there. Repeated questions play instantly from the cache.
- **License:** the XTTS-v2 weights are under the [Coqui Public Model License](https://coqui.ai/cpml), which allows
  **non-commercial** use only. A class project is fine; a commercial product would need another provider.
  The library itself (`coqui-tts`, maintained by Idiap) is MPL-2.0. Set `COQUI_TOS_AGREED=1` to accept the model
  license; without it the library asks interactively and, in a web app with no terminal, XTTS is skipped and the
  fallback voice is used.

## Reliability

- **Timeouts:** `TTS_TIMEOUT_S` per request for the cloud providers (default 20 s). Edge TTS gets a connect timeout of `TTS_TIMEOUT_S` and an overall limit of 4× that.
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
| `TTS_PROVIDER` | `xtts` | `xtts`, `edge`, `openai`, `elevenlabs`, `pyttsx3`, `silent` |
| `TTS_FALLBACK_PROVIDERS` | `pyttsx3,silent` | comma separated, tried in order |
| `TTS_FORMAT` | `wav` | `wav` or `mp3` (providers that can't do it use their own: XTTS and pyttsx3 are WAV, Edge is MP3) |
| `XTTS_REQUIRE_GPU` | `1` | skip XTTS without a CUDA GPU; `0` allows a (slow) CPU run |
| `EDGE_TTS_VOICE` / `EDGE_TTS_PITCH` | `en-US-AriaNeural` / `+0Hz` | `TTS_SPEED` sets the Edge speaking rate |
| `COQUI_TOS_AGREED` | unset | `1` accepts the XTTS-v2 model license (XTTS only) |
| `XTTS_SPEAKER` / `XTTS_SPEAKER_WAV` | `Ana Florence` / empty | built-in voice, or a reference clip to clone |
| `XTTS_LANGUAGE` / `XTTS_DEVICE` / `XTTS_MODEL` | `en` / `auto` / `tts_models/multilingual/multi-dataset/xtts_v2` | |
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
- XTTS and pyttsx3 run inside the runtime, so no text leaves it. (Edge TTS, if chosen, sends the spoken text to Microsoft.)
- Keys (only needed for the optional cloud providers) come from env vars / Colab Secrets and are never logged or cached.
- Voice cloning (`XTTS_SPEAKER_WAV`) should only use a recording of someone who agreed to it.

## Evaluation hooks (ProofAgent)

`state["tts"]` / `TTSResult.to_dict()` gives the TTS stage's evidence for each scenario: what was spoken, how long
(`est_seconds` ≤ 15), which provider, fallbacks hit and latency. Useful checks: spoken text contains no doc IDs or
URLs, mentions the top product from `table`, stays under 15 s, and `ok` is true. Set `TTS_PROVIDER=silent` for
fast, free evaluation runs that still exercise the stage.
