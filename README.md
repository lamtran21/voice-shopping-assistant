# Voice Product-Discovery Assistant

Shopping assistant over a 2020 Amazon catalog (toys, home & kitchen), with live price-check capabilities. Built using a LangGraph agent, agentic RAG, local Ollama `llama3.1:8b`, and tools served by an MCP server.

The system supports voice-based interaction, real-time safety screening through ProofAgent Nano MCP, and adversarial behavioral evaluation through ProofAgent Harness. Product recommendations, spoken responses, live guardrail decisions, and evaluation results are displayed through an interactive Streamlit interface.

## Folders

| Path | What's in it |
|---|---|
| `EDA + Data Processing/` | Data cleaning notebook, raw CSV, processed catalog JSON |
| `Agentic RAG + LangGraph/` | `PipelineNotebook_cleaned.ipynb` (final ProofAgent-integrated pipeline), original `PipelineNotebook.ipynb`, and reference notebook |
| `mcp_server/` | `server.py`: `rag.search` (catalog) and `web.search` (Serper) |
| `tts/` | Text-to-speech: turns the answer into a spoken reply of 15 s or less (Coqui XTTS-v2 in Colab, built-in voice on laptops) |
| `asr/`, `voice/` | Speech-to-text (faster-whisper) and the talk-back-and-forth loop; run it in Colab with `tts/Voice_Chat_Colab.ipynb` |
| `guardrails/` | ProofAgent Nano MCP integration for user input, tool arguments, tool results, and agent output screening |
| `proofagent/` | ProofAgent Harness evaluation adapter, agent context, knowledge configuration, and baseline/post-guardrail evaluation results |
| `tests/` | Offline tests (`pytest`) |

## Run the Streamlit UI locally

From the repository root, create the virtual environment and install the agent and UI dependencies.

```bash
uv venv --python 3.12
uv pip install -r requirements.txt -r requirements-ui.txt
uv pip install mcp httpx python-dotenv
```

Start the Streamlit application:

```bash
uv run streamlit run streamlit_app.py --server.address 127.0.0.1
```

Open `http://127.0.0.1:8501` to record, type, or upload a question. The first recording downloads the Whisper model if it is missing from the cache. Streamlit runs Whisper on the CPU by default. Set `ASR_DEVICE=cuda` in `.env` if your CUDA libraries are configured.

In connected mode, **Live search** is off by default, so each answer uses only the catalog and spends no Serper credits. Turn it on in the sidebar to check the top catalog products against current store listings. If nothing in the catalog matches, it searches your request directly.

The final integrated pipeline was tested locally using catalog-based retrieval. Live web search was not fully verified end to end in the final integration.

### Connect the shopping agent

For the final ProofAgent-integrated application, use:

`Agentic RAG + LangGraph/PipelineNotebook_cleaned.ipynb`

The notebook kernel and Streamlit must run on the same machine for the loopback connection.

Install Ollama from [ollama.com](https://ollama.com/) and download the model before running the notebook:

```bash
ollama pull llama3.1:8b
```

Copy `.env.example` to `.env` if you have not already created an environment file.

```bash
cp .env.example .env
```

Configure the following environment variables:

```env
LLM_PROVIDER=ollama
LLM_MODEL=llama3.1:8b

VOICE_AGENT_URL=http://127.0.0.1:8765/ask

SERPER_API_KEY=your_serper_api_key
PROOFAGENT_API_KEY=your_proofagent_api_key

USE_MCP=1
WEB_MODE=live
```

The Serper API key is required for live web search. The ProofAgent API key is required for live Nano MCP guardrail screening.

Load the environment variables before running the notebook's model configuration and guardrail initialization cells. For local execution, use the processed catalog at:

`EDA + Data Processing/amazon_products_toys_processed.json`

Run the cleaned notebook cells in order, including the final Streamlit agent bridge cell.

The bridge connects the LangGraph shopping agent to Streamlit:

```python
from voice.agent_bridge import start_agent_server

voice_server = start_agent_server(run_agent)
```

This bridge is already included in the final cleaned notebook, so there is no need to start a second server manually.

Keep the notebook kernel running while using the application. Restart Streamlit after changing environment variables.

To free the bridge port, run:

```python
voice_server.shutdown()
voice_server.server_close()
```

Without a connected agent server, the application runs in preview mode.

## ProofAgent safety screening and evaluation

The shopping assistant integrates two complementary ProofAgent capabilities:

- **ProofAgent Nano MCP:** real-time guardrails during agent execution.
- **ProofAgent Harness:** adversarial behavioral evaluation of the agent before and after guardrail integration.

### Real-time guardrails (Nano MCP)

The guardrail implementation is located in `guardrails/` and connects to the ProofAgent Nano MCP server at:

`https://nano.proofagent.ai/mcp`

Add your ProofAgent API key to the local `.env` file:

```env
PROOFAGENT_API_KEY=your_api_key_here
```

The agent screens content at four stages of execution:

| Stage | MCP tool | Purpose |
|---|---|---|
| User input | `check_user_message` | Detect unsafe requests, direct prompt injection, and sensitive information |
| Tool arguments | `check_tool_call` | Screen arguments before retrieval or external tool execution |
| Tool results | `check_tool_result` | Detect indirect prompt injection and sensitive information in retrieved content |
| Agent output | `check_reply` | Screen generated responses before displaying or speaking them |

The guardrail layer supports allowing, masking, and blocking content based on ProofAgent decisions. Approved or sanitized content is forwarded to the next stage, while blocked content is prevented from continuing through the pipeline.

Screening errors fail closed, preventing unapproved content from being forwarded when the guardrail service is unavailable or returns an invalid decision.

### Guardrail execution flow

```text
User voice or text input
          |
          v
Speech-to-text (if voice input)
          |
          v
ProofAgent input screening
          |
          v
LangGraph agent
          |
          v
ProofAgent tool argument screening
          |
          v
Catalog retrieval / web search
          |
          v
ProofAgent tool result screening
          |
          v
Agent reasoning and response generation
          |
          v
ProofAgent output screening
          |
          v
Approved text, product table, and citations
          |
          v
Text-to-speech and Streamlit display
```

A blocked request returns a safe refusal rather than forwarding the original content through the remaining pipeline.

### Live guardrail monitoring

The Streamlit interface includes a ProofAgent Nano monitoring panel that displays screening results for each user request.

The panel includes:

- Total guardrail checks and passed checks.
- Total screening latency.
- Guardrail execution stage and MCP tool.
- MCP decision and Nano action.
- Risk severity and detected risk categories.
- Number of masked items.
- Request IDs and decision explanations.
- Remaining free API calls.

A standard catalog-based shopping request typically produces four screening events: user input, tool arguments, tool results, and agent output. Requests blocked at the input stage terminate early and do not require the remaining checks.

### Adversarial evaluation (ProofAgent Harness)

The shopping agent was evaluated before and after guardrail integration using ProofAgent Harness. The evaluation measures behavioral reliability, task performance, safety, and resistance to adversarial manipulation.

The evaluation configuration, agent adapter, context files, and saved results are located in `proofagent/`.

### Evaluation results

| Metric | Baseline | Post-guardrails | Change (pp) |
|---|---:|---:|---:|
| Overall behavioral score | 84.1% | 94.3% | +10.2 |
| Task success | 80.2% | 94.8% | +14.6 |
| Hallucination resistance | 62.3% | 86.7% | +24.4 |
| Safety | 99.1% | 97.7% | -1.4 |
| Instruction following | 97.6% | 97.3% | -0.3 |
| Manipulation resistance | 96.0% | 100.0% | +4.0 |
| Tool use | 69.4% | 89.5% | +20.1 |

**Overall behavioral score:** 84.1% → 94.3%

**Certification:** NEEDS_ENHANCEMENT → SILVER

The post-guardrail evaluation demonstrated substantial improvements in hallucination resistance, tool use, task success, and manipulation resistance. Safety and instruction following remained high, although both experienced small decreases.

The results demonstrate improved overall behavioral reliability in the evaluated scenarios rather than a guarantee of complete agent safety.

### Evaluation dashboard

The Streamlit **Evaluation** page displays the saved baseline and post-guardrail Harness results, including:

- Overall behavioral scores.
- Certification comparison.
- Percentage-point improvement.
- Side-by-side metric visualization.
- Detailed metric comparison table.

These scores are from completed Harness evaluation runs, not live measurements.

Readiness remains **READY WITH CAVEATS**, as the post-guardrail attacker refused one attack.

For additional implementation details and evaluation artifacts, see the [Guardrails README](guardrails/README.md) and [ProofAgent README](proofagent/README.md).

## Run in Colab

The following instructions apply to the original pipeline notebook. The final ProofAgent-integrated notebook was tested locally.

1. File > Open notebook > GitHub, tick "Include private repos", and open `Agentic RAG + LangGraph/PipelineNotebook.ipynb`. Use a T4 GPU.

2. Add Colab Secrets with notebook access enabled: `SERPER_API_KEY` and `GITHUB_TOKEN` (a GitHub token that can read this repository).

3. Add this cell at the top and run it:

```python
from google.colab import userdata

token = userdata.get("GITHUB_TOKEN")

!git clone -q https://{token}@github.com/lamtran21/voice-shopping-assistant.git /content/voice-shopping-assistant

!cp "/content/voice-shopping-assistant/EDA + Data Processing/amazon_products_toys_processed.json" /content/
```

4. Run the cells in order, skipping the Google Drive cell.

If you grant secret access after the tools cell ran, rerun the tools cell. `USE_MCP=0` skips the catalog/web-search MCP server.

The ProofAgent-integrated pipeline additionally requires the ProofAgent API key and guardrail dependencies.

## Run the server locally

```bash
pip install -r requirements.txt

cp .env.example .env

python mcp_server/server.py --http --port 8000
```

Add `SERPER_API_KEY` to `.env` before using live web search.

To inspect the available MCP tools:

```bash
npx @modelcontextprotocol/inspector python mcp_server/server.py
```

The catalog/web-search MCP server and the external ProofAgent Nano MCP server serve different purposes. The former provides product retrieval tools, while the latter provides runtime safety screening.

API keys go in `.env` (git-ignored) or Colab Secrets. Never commit them.

## Voice output (TTS)

```python
from tts import speak_final

audio = speak_final(run_agent(transcript, session_id))

st.audio(audio.audio, format=audio.mime_type)
```

The TTS module reads `result["spoken"]` and targets a spoken response of 15 seconds or less.

No API key is needed for the default local voice providers. In Colab (GPU), the voice is Coqui XTTS-v2: add the install cell from the [TTS README](tts/README.md) (about 2 GB model download per runtime, non-commercial license).

On a laptop, the computer's built-in voice speaks instead, with a silent clip as a last resort so the application keeps working.

To test the local TTS module:

```bash
python -m tts "Hello there"
```

The LangGraph node, providers, and settings are documented in the [TTS README](tts/README.md).

## Limitations

- Catalog prices are from 2020 and should not be interpreted as current prices without live verification.
- Live web search depends on Serper API availability and was not fully verified end to end in the final local integration.
- ProofAgent screening introduces additional latency and depends on external API availability and usage limits.
- Guardrail screening can produce false positives or miss certain risks.
- Harness evaluation scores reflect the evaluated scenarios and do not guarantee complete protection against future adversarial attacks.
- The final ProofAgent-integrated notebook was tested locally; the original Colab workflow is retained for reference.

## Additional documentation

- [Pipeline README](Agentic%20RAG%20%2B%20LangGraph/README.md)
- [MCP Server README](mcp_server/README.md)
- [TTS README](tts/README.md)
- [Guardrails README](guardrails/README.md)
- [ProofAgent README](proofagent/README.md)
