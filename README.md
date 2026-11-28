# Voice Product-Discovery Assistant

Class final project. You ask for a product, the assistant finds it in a private Amazon 2020 catalog (Toys & Games, Home & Kitchen, 7,276 products) and can check live prices on the web.
It's a LangGraph agent with agentic RAG, running a local Ollama `llama3.1:8b` in Google Colab. The tools are served by an MCP server.

## Folders

| Path | What's in it |
|---|---|
| `EDA + Data Processing/` | `EDA_DataProccessing.ipynb`, the raw CSV (`amazonProduct-data.csv`) and the processed catalog (`amazon_products_toys_processed.json`) |
| `Agentic RAG + LangGraph/` | `PipelineNotebook.ipynb` (the one to run), `REFERENCE AgenticRag+LangGraph Notebook.ipynb` (same pipeline plus evaluation), `README.md` |
| `mcp_server/` | `server.py` with the `rag.search` and `web.search` tools (web search uses Serper), `README.md` |
| `requirements.txt`, `.env.example` | Dependencies and the env template |

## Status

| Component | Status |
|---|---|
| Data prep (EDA, cleaning) | Done |
| LangGraph pipeline | Done |
| Agentic RAG | Done |
| MCP server | Done |
| ASR, TTS, UI, ProofAgent | Not done (other teammates) |

## Quick start (Colab)

1. Open the notebook from GitHub: in Colab, File > Open notebook > GitHub, tick "Include private repos", pick `lamtran21/voice-shopping-assistant` and `Agentic RAG + LangGraph/PipelineNotebook.ipynb`. Pick a GPU runtime (T4).
2. In Colab Secrets (key icon on the left) add, with notebook access on:
   - `SERPER_API_KEY`: your Serper key
   - `GITHUB_TOKEN`: a GitHub token with read access to this repo (GitHub > Settings > Developer settings > Fine-grained tokens), needed because the repo is private

   Every new copy of the notebook asks for access again. If you click "Grant access" after the tools cell already ran, rerun the tools cell.
3. Add a cell at the top and run it. It clones the repo (so the notebook can find `mcp_server/`) and copies the catalog where the notebook looks for it:
   ```python
   from google.colab import userdata
   token = userdata.get("GITHUB_TOKEN")
   !git clone -q https://{token}@github.com/lamtran21/voice-shopping-assistant.git /content/voice-shopping-assistant
   !cp "/content/voice-shopping-assistant/EDA + Data Processing/amazon_products_toys_processed.json" /content/
   ```
4. Run the cells in order. Skip the Google Drive cell (`auth.authenticate_user()`); the next cell loads the catalog you just copied.

The tools cell starts the MCP server for you and prints the tools it found. Set `USE_MCP=0` to skip MCP and use the local tools.

## Quick start (local, server only)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then put your SERPER_API_KEY in .env
python mcp_server/server.py --http --port 8000
```

To try the tools by hand:

```bash
npx @modelcontextprotocol/inspector python mcp_server/server.py
```

The first start builds `chroma_db/` if it's missing, which takes a few minutes on CPU.

## Secrets

- Locally, keys go in `.env`. It's in `.gitignore`.
- In Colab, use Secrets.
- Never commit keys.

## More details

- [Agentic RAG + LangGraph/README.md](Agentic%20RAG%20%2B%20LangGraph/README.md): pipeline, retrieval, prompts, evaluation.
- [mcp_server/README.md](mcp_server/README.md): tool schemas, caching, rate limits, test modes.
