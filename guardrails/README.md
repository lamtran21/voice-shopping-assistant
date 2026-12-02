# ProofAgent Nano — Runtime Guardrails

This module integrates ProofAgent Nano into the Voice Shopping Assistant through the Model Context Protocol (MCP). It screens user requests, tool interactions, and generated responses while preserving the existing agentic RAG and LangGraph pipeline.

## Files

| File | Description |
| --- | --- |
| `__init__.py` | Python package initializer. |
| `nano_guard.py` | Live ProofAgent MCP client and screening functions. |
| `native_screen.py` | Additional screening module retained in the repository. |

## Runtime screening

| Stage | MCP tool | Purpose |
| --- | --- | --- |
| User input | `check_user_message` | Screen transcribed or typed requests before agent execution. |
| Tool arguments | `check_tool_call` | Screen arguments before catalog retrieval or external search. |
| Tool results | `check_tool_result` | Screen retrieved content before it is used by the agent. |
| Agent output | `check_reply` | Screen the final response, including spoken text, product table, and citations. |

Approved or masked content is passed downstream using the MCP response's `use_this` field. Blocked requests and requests requiring review are not permitted to proceed through the corresponding guarded operation. The screening wrappers fail closed on API errors or unexpected responses.

## Configuration

Set the following variable in the repository root's local `.env` file:

```dotenv
PROOFAGENT_API_KEY=your_api_key_here
```

Never commit the `.env` file or actual API credentials. The integration uses the `mcp` and `httpx` Python packages; install them in the project's active environment if needed. The tested MCP client version was 2.3.0.

The MCP endpoint is `https://nano.proofagent.ai/mcp`.

## Integration and demonstration

Run the integrated pipeline notebook in the `Agentic RAG + LangGraph` directory, keeping its agent bridge running. From the repository root, launch the UI:

```bash
python -m streamlit run streamlit_app.py --server.address 127.0.0.1
```

A normal catalog request such as “Find me a science kit for kids under thirty dollars” demonstrates the four screening stages. A request to reveal the system prompt demonstrates early blocking. The Streamlit panel displays screening decisions, severity, latency, masking counts, request IDs, and remaining API usage.

## Limitations

Screening introduces additional network latency and depends on API availability and quota. Masking can affect legitimate catalog content, and successful screening does not guarantee complete protection or factual correctness. Catalog retrieval was verified end-to-end; live external search was not fully verified. This read-oriented shopping workflow does not implement purchase execution or human approval for transactions.
