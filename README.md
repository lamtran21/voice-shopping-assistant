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

## Run the Streamlit UI locally

From the repository root, create the virtual environment and install the UI dependencies.

```powershell
uv venv --python 3.12
uv pip install -r requirements-ui.txt
uv run streamlit run streamlit_app.py --server.address 127.0.0.1
```

Open `http://127.0.0.1:8501` to record, type, or upload a question. The first recording downloads the Whisper model if it is missing from the cache. Streamlit runs Whisper on the CPU by default. Set `ASR_DEVICE=cuda` in `.env` if your CUDA libraries are configured.

In connected mode, **Live search** is on by default: the app checks relevant catalog products online, and if none match, it searches your request directly. Turn it off in the sidebar to use only the catalog.

### Connect the shopping agent

Run `PipelineNotebook.ipynb` until it defines `run_agent`. The notebook kernel and Streamlit must run on the same machine for the loopback connection.

For local runs, install the agent dependencies with `uv pip install -r requirements.txt`. Set `LLM_PROVIDER`, `LLM_MODEL`, and `SERPER_API_KEY` in `.env`, then load that file before the notebook's model configuration cell. If you use Ollama, start it and pull your model before running the notebook. Skip the Colab install and Google Drive cells, and point the catalog loading cell at `EDA + Data Processing/amazon_products_toys_processed.json` in this checkout.

From a notebook cell with the repository on the Python path, run:

```python
from voice.agent_bridge import start_agent_server

voice_server = start_agent_server(run_agent)
```

Set `VOICE_AGENT_URL=http://127.0.0.1:8765/ask` in `.env`, then restart Streamlit. Keep the notebook kernel running while you use the app. To free the port, call `voice_server.shutdown()` and `voice_server.server_close()`.

### Show ProofAgent results

Set `PROOFAGENT_RESULTS` in `.env` to the path of the team's JSON scorecard. The **Evaluation** page reads the following fields:

- `scorecard` is a list of records. Use one row per metric and include its name and measured score.
- `failure_cases` is a list of records. Each record can include `scenario`, `stage`, `observed`, and `improvement`.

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
