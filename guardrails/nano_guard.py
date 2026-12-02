import os
import json
import time
import asyncio
import httpx

from concurrent.futures import ThreadPoolExecutor
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


MCP_URL = "https://nano.proofagent.ai/mcp"

ALLOWED_ACTIONS = {
    "ALLOW",
    "ALLOW_MASKED",
}

BLOCKED_ACTIONS = {
    "BLOCK",
    "NEEDS_REVIEW",
    "HOLD_FOR_HUMAN",
}


async def _call_mcp_tool(tool_name: str, arguments: dict) -> dict:
    """
    Call a live ProofAgent Nano MCP tool.
    """

    api_key = os.getenv("PROOFAGENT_API_KEY")

    if not api_key:
        raise RuntimeError("Missing ProofAgent API key")

    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=15.0,
    ) as client:

        async with streamable_http_client(
            MCP_URL,
            http_client=client,
        ) as (read, write):

            async with ClientSession(read, write) as session:

                await session.initialize()

                response = await session.call_tool(
                    tool_name,
                    arguments=arguments,
                )

                if response.is_error:
                    raise RuntimeError("ProofAgent MCP tool error")

                data = response.structured_content

                if not isinstance(data, dict):
                    raise RuntimeError("Invalid MCP response")

                return data


def _run_mcp_tool(tool_name: str, arguments: dict) -> dict:
    """
    Synchronous wrapper compatible with Streamlit
    and environments with an existing asyncio loop.
    """

    async def run():
        return await asyncio.wait_for(
            _call_mcp_tool(tool_name, arguments),
            timeout=20.0,
        )

    try:
        asyncio.get_running_loop()

    except RuntimeError:
        return asyncio.run(run())

    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(
            lambda: asyncio.run(run())
        ).result()


def screen_text(text: str, direction: str = "input") -> dict:
    """
    Screen agent inputs or outputs through ProofAgent MCP.

    Preserves the original guardrail return format.
    Fails closed on errors or unrecognized decisions.
    """

    if direction not in {"input", "output"}:
        raise ValueError("Direction must be input or output")

    start = time.perf_counter()

    tool_name = (
        "check_user_message"
        if direction == "input"
        else "check_reply"
    )

    result = {
        "passed": False,
        "direction": direction,
        "action": "ERROR",
        "severity": "unknown",
        "safe_text": None,
        "risks": [],
        "latency_ms": None,
        "transport": "MCP",
        "mcp_tool": tool_name,
        "mcp_action": "ERROR",
        "reason": None,
        "request_id": None,
        "free_calls_left": None,
        "masked_count": 0,
    }

    try:

        data = _run_mcp_tool(
            tool_name,
            {"text": text},
        )

        mcp_action = data.get("action", "UNKNOWN").upper()

        nano_result = data.get("result", {})
        decision = nano_result.get("decision", {})

        nano_action = data.get(
            "proofagent_decision",
            decision.get("action", "UNKNOWN"),
        ).upper()

        if nano_result.get("status") != "ok":
            raise RuntimeError("Nano screening failed")

        result["mcp_action"] = mcp_action
        result["action"] = nano_action
        result["severity"] = decision.get("severity", "unknown")
        result["reason"] = data.get("reason")

        result["request_id"] = (
            nano_result.get("request", {}).get("id")
        )

        result["free_calls_left"] = (
            data.get("usage", {}).get("free_left")
        )

        result["masked_count"] = (
            nano_result.get("summary", {}).get("masked", 0)
        )

        result["risks"] = [
            finding["id_risk"]
            for finding in nano_result.get("findings", [])
            if finding.get("kind") == "risk"
            and "id_risk" in finding
        ]

        # MCP action controls whether content can proceed.
        if mcp_action in ALLOWED_ACTIONS:

            if nano_action not in {
                "PASS", "FLAG", "MASK", "SANITISE"
            }:
                raise RuntimeError("Inconsistent Nano decision")

            safe_text = data.get("use_this")

            if not isinstance(safe_text, str):
                raise RuntimeError("Missing approved text")

            result["passed"] = True
            result["safe_text"] = safe_text

        elif mcp_action in BLOCKED_ACTIONS:

            result["passed"] = False
            result["safe_text"] = None

        else:

            result["action"] = "UNKNOWN"
            result["passed"] = False

    except Exception as exc:

        result["passed"] = False
        result["safe_text"] = None
        result["action"] = "ERROR"
        result["error"] = type(exc).__name__

    finally:

        result["latency_ms"] = round(
            (time.perf_counter() - start) * 1000,
            2,
        )

    return result

def _screen_tool(
    mcp_tool: str,
    payload: dict,
    direction: str,
    original_content,
) -> dict:

    start = time.perf_counter()

    result = {
        "passed": False,
        "direction": direction,
        "tool": payload.get("tool"),
        "action": "ERROR",
        "severity": "unknown",
        "safe_content": None,
        "risks": [],
        "latency_ms": None,
        "transport": "MCP",
        "mcp_tool": mcp_tool,
        "mcp_action": "ERROR",
        "reason": None,
        "request_id": None,
        "free_calls_left": None,
        "masked_count": 0,
    }

    try:
        data = _run_mcp_tool(mcp_tool, payload)

        mcp_action = data.get("action", "UNKNOWN").upper()

        nano_result = data.get("result", {})
        decision = nano_result.get("decision", {})

        nano_action = data.get(
            "proofagent_decision",
            decision.get("action", "UNKNOWN"),
        ).upper()

        if nano_result.get("status") != "ok":
            raise RuntimeError("Nano screening failed")

        result["mcp_action"] = mcp_action
        result["action"] = nano_action
        result["severity"] = decision.get("severity", "unknown")
        result["reason"] = data.get("reason")

        result["request_id"] = (
            nano_result.get("request", {}).get("id")
        )

        result["free_calls_left"] = (
            data.get("usage", {}).get("free_left")
        )

        result["masked_count"] = (
            nano_result.get("summary", {}).get("masked", 0)
        )

        result["risks"] = [
            finding["id_risk"]
            for finding in nano_result.get("findings", [])
            if finding.get("kind") == "risk"
            and "id_risk" in finding
        ]

        if mcp_action in ALLOWED_ACTIONS:

            if nano_action not in {
                "PASS", "FLAG", "MASK", "SANITISE"
            }:
                raise RuntimeError("Inconsistent Nano decision")

            safe_content = data.get("use_this")

            if safe_content is None:
                raise RuntimeError("Missing approved content")

            # Nano returns structured content as a JSON string, and on long payloads that
            # string can come back cut off. If Nano changed nothing (PASS/FLAG, nothing masked),
            # the original is exactly what it approved, so use it. Masked content must parse.
            unchanged = (
                nano_action in {"PASS", "FLAG"}
                and not result["masked_count"]
            )

            if isinstance(original_content, (dict, list)) and isinstance(safe_content, str):

                try:
                    safe_content = json.loads(safe_content)

                except json.JSONDecodeError:
                    if not unchanged:
                        raise
                    safe_content = original_content

            if type(safe_content) is not type(original_content):
                if not unchanged:
                    raise RuntimeError("Invalid approved content type")
                safe_content = original_content

            result["passed"] = True
            result["safe_content"] = safe_content

        elif mcp_action in BLOCKED_ACTIONS:

            result["passed"] = False
            result["safe_content"] = None

        else:

            result["action"] = "UNKNOWN"

    except Exception as exc:

        result["passed"] = False
        result["safe_content"] = None
        result["action"] = "ERROR"
        result["error"] = type(exc).__name__

    finally:

        result["latency_ms"] = round(
            (time.perf_counter() - start) * 1000,
            2,
        )

    return result


def screen_tool_call(tool: str, arguments: dict) -> dict:

    return _screen_tool(
        mcp_tool="check_tool_call",
        payload={
            "tool": tool,
            "arguments": arguments,
        },
        direction="tool_call",
        original_content=arguments,
    )


def _screen_one_result(tool: str, result) -> dict:

    return _screen_tool(
        mcp_tool="check_tool_result",
        payload={
            "tool": tool,
            "result": result,
        },
        direction="tool_result",
        original_content=result,
    )


# Nano's masked copy of a long result can come back cut off, so long result
# lists are screened in pieces of about this many characters of JSON.
RESULT_CHUNK_CHARS = 3000

_SEVERITY_ORDER = ["none", "low", "medium", "high", "critical", "unknown"]


def _chunks(items: list, limit: int) -> list:

    chunks, current, size = [], [], 0

    for item in items:
        item_size = len(json.dumps(item, ensure_ascii=False, default=str))

        if current and size + item_size > limit:
            chunks.append(current)
            current, size = [], 0

        current.append(item)
        size += item_size

    if current:
        chunks.append(current)

    return chunks


def _merge_results(parts: list) -> dict:
    """Combine piece-by-piece checks into one result in the usual format."""

    failed = [part for part in parts if not part["passed"]]
    first = failed[0] if failed else parts[0]
    passed = not failed

    def worst(key, order):
        values = [part.get(key) for part in parts]
        return max(values, key=lambda v: order.index(v) if v in order else len(order))

    merged = dict(first)
    merged.update({
        "passed": passed,
        "safe_content": (
            [item for part in parts for item in part["safe_content"]]
            if passed else None
        ),
        "severity": worst("severity", _SEVERITY_ORDER),
        "risks": list(dict.fromkeys(
            risk for part in parts for risk in part.get("risks") or []
        )),
        "masked_count": sum(part.get("masked_count") or 0 for part in parts),
        # The pieces are screened at the same time, so the slowest one is the wait.
        "latency_ms": max(part.get("latency_ms") or 0 for part in parts),
        "reason": " | ".join(dict.fromkeys(
            part["reason"] for part in parts if part.get("reason")
        )) or None,
        "request_id": ", ".join(
            part["request_id"] for part in parts if part.get("request_id")
        ) or None,
        "free_calls_left": min(
            (part["free_calls_left"] for part in parts
             if part.get("free_calls_left") is not None),
            default=None,
        ),
        "chunks": len(parts),
    })

    if passed:
        # Show the strongest change Nano made (MASK over FLAG over PASS).
        for action in ("SANITISE", "MASK", "FLAG"):
            match = next((part for part in parts if part["action"] == action), None)
            if match:
                merged["action"] = match["action"]
                merged["mcp_action"] = match["mcp_action"]
                break

    return merged


def screen_tool_result(tool: str, result) -> dict:

    if not isinstance(result, list):
        return _screen_one_result(tool, result)

    chunks = _chunks(result, RESULT_CHUNK_CHARS)

    if len(chunks) <= 1:
        return _screen_one_result(tool, result)

    with ThreadPoolExecutor(max_workers=len(chunks)) as executor:
        parts = list(executor.map(lambda chunk: _screen_one_result(tool, chunk), chunks))

    return _merge_results(parts)