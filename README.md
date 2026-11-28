# Voice Product-Discovery Assistant

Shopping assistant over a 2020 Amazon catalog (toys, home & kitchen), with live price checks. LangGraph agent + agentic RAG, local Ollama `llama3.1:8b`, tools served by an MCP server.

## Folders

| Path | What's in it |
|---|---|
| `EDA + Data Processing/` | Data cleaning notebook, raw CSV, processed catalog JSON |
| `Agentic RAG + LangGraph/` | `PipelineNotebook.ipynb` (run this), REFERENCE notebook (same + evaluation) |
| `mcp_server/` | `server.py`: `rag.search` (catalog) and `web.search` (Serper) |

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

More: [pipeline README](Agentic%20RAG%20%2B%20LangGraph/README.md), [MCP server README](mcp_server/README.md).
