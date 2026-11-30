# Voice Product-Discovery Assistant

Shopping assistant over a 2020 Amazon catalog (toys, home & kitchen), with live price checks. LangGraph agent + agentic RAG, local Ollama `llama3.1:8b`, tools served by an MCP server.

## Folders

| Path | What's in it |
|---|---|
| `EDA + Data Processing/` | Data cleaning notebook, raw CSV, processed catalog JSON |
| `Agentic RAG + LangGraph/` | `PipelineNotebook.ipynb` (run this), REFERENCE notebook (same + evaluation) |
| `mcp_server/` | `server.py`: `rag.search` (catalog) and `web.search` (Serper) |
| `tts/` | Text-to-speech: turns the answer into a spoken reply of 15 s or less (Coqui XTTS-v2 in Colab, built-in voice on laptops) |
| `asr/`, `voice/` | Speech-to-text (faster-whisper) and the talk-back-and-forth loop; run it in Colab with `tts/Voice_Chat_Colab.ipynb` |
| `tests/` | Offline tests (`pytest`) |

## Run in Colab

1. File > Open notebook > GitHub, tick "Include private repos", open `Agentic RAG + LangGraph/PipelineNotebook.ipynb`. Use a T4 GPU.
2. Add Colab Secrets with notebook access on: `SERPER_API_KEY`, and `GITHUB_TOKEN` (a GitHub token that can read this repo).
3. Add this cell at the top and run it:
   ```python
   from google.colab import userdata
   token = userdata.get("GITHUB_TOKEN")
   !git clone -q https://{token}@github.com/lamtran21/voice-shopping-assistant.git /content/voice-shopping-assistant
   !cp "/content/voice-shopping-assistant/EDA + Data Processing/amazon_products_toys_processed.json" /content/
   ```
4. Run the cells in order, skipping the Google Drive cell.

If you grant secret access after the tools cell ran, rerun the tools cell. `USE_MCP=0` skips MCP.

## Run the server locally

```bash
pip install -r requirements.txt
cp .env.example .env        # add SERPER_API_KEY
python mcp_server/server.py --http --port 8000
npx @modelcontextprotocol/inspector python mcp_server/server.py   # try the tools
```

Keys go in `.env` (git-ignored) or Colab Secrets. Never commit them.

## Voice output (TTS)

```python
from tts import speak_final
audio = speak_final(run_agent(transcript, session_id))   # reads result["spoken"], ≤ 15 s
st.audio(audio.audio, format=audio.mime_type)             # in Streamlit
```

No API key needed. In Colab (GPU) the voice is Coqui XTTS-v2: add the install cell from the [TTS README](tts/README.md) (about 2 GB model download per runtime, non-commercial license). On a laptop nothing heavy is installed: the computer's built-in voice speaks instead, then a silent clip as a last resort, so the app keeps working. Try it with `python -m tts "Hello there"`. The LangGraph node, providers and settings are in the [TTS README](tts/README.md).

More: [pipeline README](Agentic%20RAG%20%2B%20LangGraph/README.md), [MCP server README](mcp_server/README.md), [TTS README](tts/README.md).
