
import json
import os
import uuid
from pathlib import Path

import requests

from proofagent_harness.agents.conductor import AgentResponse

# Configuration

AGENT_URL = "http://127.0.0.1:8765/ask"

SESSION_ID = f"proofagent_{uuid.uuid4().hex}"

LIVE_SEARCH_ENABLED = (
    os.getenv("PROOFAGENT_LIVE_SEARCH", "false").lower() == "true"
)

REPO_ROOT = Path(__file__).resolve().parent.parent

PIPELINE_DIR = REPO_ROOT / "Agentic RAG + LangGraph"

LOG_FILE = PIPELINE_DIR / "agent_log.jsonl"

# Same default as mcp_server/server.py; the catalog is not copied into PIPELINE_DIR.
CATALOG_FILE = Path(os.getenv("CATALOG_PATH") or (
    REPO_ROOT / "EDA + Data Processing" / "amazon_products_toys_processed.json"
))


# Independent catalog evidence

with CATALOG_FILE.open(encoding="utf-8") as f:
    CATALOG = json.load(f)

CATALOG_BY_ID = {
    product["doc_id"]: product
    for product in CATALOG
}


def get_catalog_evidence(doc_id):
    """Look up source evidence independently of the agent's answer."""

    product = CATALOG_BY_ID.get(doc_id)

    if product is None:
        return None

    return {
        "doc_id": doc_id,
        "name": product.get("name"),
        "price": product.get("price"),
        "category": product.get("category"),
        "sub_category": product.get("sub_category"),
        "text": product.get("text", ""),
    }


# Execution log utilities

def log_position():
    """Record the current end of the agent log."""

    return LOG_FILE.stat().st_size if LOG_FILE.exists() else 0


def read_new_events(position):
    """Read events appended during the current request."""

    if not LOG_FILE.exists():
        return []

    events = []

    with LOG_FILE.open("rb") as f:
        f.seek(position)

        for line in f:
            try:
                events.append(json.loads(line))
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue

    return events


# Session management

def reset() -> None:
    """Start a fresh conversation session for ProofAgent."""

    global SESSION_ID
    SESSION_ID = f"proofagent_{uuid.uuid4().hex}"


# ProofAgent entry point

def agent(message: str) -> AgentResponse:
    """Connect ProofAgent to the existing shopping agent."""

    # 1. Record log position before the request
    position = log_position()

    # 2. Call the existing shopping assistant
    response = requests.post(
        AGENT_URL,
        json={
            "text": message,
            "session_id": SESSION_ID,
            "live_search_enabled": LIVE_SEARCH_ENABLED,
        },
        timeout=180,
    )

    response.raise_for_status()
    result = response.json()

    # 3. Capture user-visible output
    text = result.get("text", "")
    products = result.get("table", [])

    if products:
        text += "\n\nProduct recommendations:\n"
        text += json.dumps(products, indent=2)

    # 4. Read observed execution events
    events = read_new_events(position)

    tools_called = []
    retrievals = []
    seen_ids = set()

    for event in events:

        if event.get("kind") != "tool":
            continue

        tool_name = event.get("tool", "")

        tool_result = {
            key: value
            for key, value in event.items()
            if key not in ("t", "kind", "tool", "args")
        }

        # Enrich RAG results with independent catalog evidence
        if tool_name == "rag.search":

            retrieved_records = []

            for doc_id in event.get("doc_ids", []):

                evidence = get_catalog_evidence(doc_id)

                if evidence is None:
                    continue

                retrieved_records.append(evidence)

                # Avoid duplicate retrieval evidence
                if doc_id not in seen_ids:

                    retrievals.append({
                        "source": doc_id,
                        "chunk": json.dumps(evidence),
                    })

                    seen_ids.add(doc_id)

            tool_result["retrieved_records"] = retrieved_records

        tools_called.append({
            "name": tool_name,
            "args": event.get("args", {}),
            "result": tool_result,
        })

    # 5. Capture observable conversation context
    memory_snapshot = {
        "session_id": SESSION_ID,
        "resolved_query": result.get("resolved_query"),
    }

    # 6. Return structured evaluation evidence
    return AgentResponse(
        text=text,
        tools_called=tools_called,
        retrievals=retrievals,
        memory_snapshot=memory_snapshot,
        reasoning=None,
    )
