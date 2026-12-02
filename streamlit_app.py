"""Streamlit interface for the voice shopping assistant."""

import json
import logging
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import altair as alt
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from voice.agent_bridge import notebook_agent
from voice.conversation import Turn, VoiceSession
from voice.ui_preview import EXAMPLE_QUESTION, preview_agent

ROOT = Path(__file__).resolve().parent
log = logging.getLogger(__name__)
USER_AVATAR = ":material/person:"
ASSISTANT_AVATAR = ":material/shopping_bag:"
SUGGESTIONS = (
    "Find me a science kit for kids under $30.",
    "What's a good LEGO set for an 8-year-old?",
    "Compare wooden puzzles for toddlers.",
    "Board games for family night under $25.",
)

STYLES = """
<style>
    .block-container { max-width: 58rem; padding-top: 2.5rem; padding-bottom: 7rem; }
    h1 { letter-spacing: -0.03em; }
    [data-testid="stChatMessage"] { background: transparent; }
    [class*="st-key-spoken_"] { background: var(--st-secondary-background-color, #EEEAF9); }
    [class*="st-key-spoken_"] [data-testid="stMarkdownContainer"] p { font-size: 1.05rem; font-weight: 500; }
</style>
"""

STEP_LABELS = {
    "guardrail_input": "ProofAgent input screening",
    "guardrail_output": "ProofAgent output screening",
    "guardrail_tool_call": "ProofAgent tool call screening",
    "guardrail_tool_result": "ProofAgent tool result screening",
    "contextualize": "Resolve follow-up",
    "router": "Identify the request",
    "planner": "Choose sources and filters",
    "retriever": "Search for products",
    "answerer": "Draft the recommendation",
    "critic": "Check the recommendation",
    "finalize": "Prepare results and sources",
    "refuse": "Respond to the request",
    "no_results": "Report no matches",
    "catalog_example": "Load catalog example",
}

STEP_PROGRESS = {
    "contextualize": "Checking whether this is a follow-up…",
    "router": "Identifying the product and any constraints…",
    "planner": "Choosing the catalog and live sources…",
    "retriever": "Searching for products and checking requested sources…",
    "answerer": "Writing a recommendation from the results…",
    "critic": "Checking prices, citations, and constraints…",
    "finalize": "Putting the results and sources together…",
}

def step_description(step: dict) -> str:
    node, summary = step["node"], str(step.get("summary", ""))
    if node == "contextualize" and summary == "first turn; unchanged":
        return "Started a new shopping request."
    if node == "contextualize" and (followup := re.search(r"followup=True\s*→\s*'(.+)'", summary)):
        return f"Read this as a follow-up: “{followup[1]}”"
    if node == "contextualize" and "followup=False" in summary:
        return "Treated this as a new request."
    if node == "router":
        if budget := re.search(r"\bmax_price=(\d+(?:\.\d+)?)", summary):
            return f"Identified an upper budget of ${float(budget[1]):g}."
        return "Identified the type of request."
    if node == "planner" and " web=" in summary:
        if " web=True" in summary:
            return "Check relevant catalog products online, or search the request directly if none match."
        if summary.endswith("fallback=True"):
            return "Search the catalog first. Use live listings if there are no matches."
        return "Search the catalog."
    if match := re.fullmatch(r"rag\.search .* → (\d+) results", summary):
        return f"Catalog search returned {match[1]} products."
    if match := re.fullmatch(r"web\.search reconciled (\d+)/(\d+) products", summary):
        return f"Live search matched {match[1]} of {match[2]} catalog products."
    if node == "answerer":
        return "Drafted a recommendation from the evidence."
    if node == "critic" and summary.startswith("verdict=pass"):
        return "Recommendation passed the checks."
    if node == "critic" and summary.startswith("verdict=revise"):
        return "The recommendation needs a revision."
    if node == "finalize":
        return "Prepared the reply and source citations."
    return summary


def reply_markdown(text: str) -> str:
    """Keep the agent's line breaks: Markdown joins single newlines, so "•" lines become
    list items and other lines get hard breaks. "$" is escaped so prices never turn into math."""
    lines = []
    for line in text.replace("$", r"\$").splitlines():
        bullet = re.match(r"\s*[•●▪‣◦]\s*", line)
        if bullet:
            lines.append("- " + line[bullet.end():])
        elif lines and lines[-1].startswith("- ") and line.strip():
            lines.extend(["", line])        # a paragraph after a list must not join the last item
        else:
            lines.append(line)
    return re.sub(r"(?<=[^\n])\n(?=[^\n-])", "  \n", "\n".join(lines))


def web_url(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
        if parsed.scheme in {"https", "http"} and parsed.hostname:
            return value
    except ValueError:
        pass
    return None


def show_products(rows: list[dict], *, live_requested: bool = False) -> None:
    columns = {
        "Product": st.column_config.TextColumn("Product", width="medium"),
        "Price": st.column_config.NumberColumn("2020 catalog price", format="dollar"),
        "Live price": st.column_config.NumberColumn("Live price", format="dollar"),
        "Live source": st.column_config.LinkColumn("Live source", display_text="Open listing"),
        "Source": st.column_config.TextColumn("Source"),
        "Citation": st.column_config.TextColumn("Catalog document ID"),
        "Live rating": st.column_config.NumberColumn("Live rating", format="%.1f"),
        "Seller": st.column_config.TextColumn("Live seller"),
        "Availability": st.column_config.TextColumn("Live availability"),
        "Price check": st.column_config.TextColumn("Price check"),
        "Category": st.column_config.TextColumn("Category"),
    }
    products = pd.DataFrame(rows).reindex(columns=list(columns))
    for name in ("Price", "Live price", "Live rating"):
        products[name] = pd.to_numeric(products[name], errors="coerce")
    products["Live source"] = products["Live source"].map(web_url)
    catalog_only = products["Live price"].isna().all() and products["Live source"].isna().all()
    if products["Source"].nunique(dropna=True) <= 1:
        products = products.drop(columns="Source")  # same for every row; the caption says where it came from
    # Document IDs live in the Sources expander. Drop columns the agent left empty.
    products = (products.drop(columns="Citation").replace(r"^\s*$", None, regex=True)
                .dropna(axis="columns", how="all"))
    columns["Product"] = st.column_config.TextColumn("Product", width="large", pinned=True)
    st.dataframe(products, column_config=columns, hide_index=True, width="stretch", placeholder="—")
    if catalog_only:
        st.caption("Prices are from the 2020 catalog." if live_requested
                   else "Prices are from the 2020 catalog. Turn on live search to check current listings.")


def show_evaluation() -> None:
    st.title("ProofAgent evaluation", anchor=False)
    before_path = ROOT / "proofagent/results/baseline_corrected.json"
    after_path = ROOT / "proofagent/results/post_guardrails.json"
    if before_path.is_file() and after_path.is_file():
        try:
            before, after = [json.loads(p.read_text(encoding="utf-8")) for p in (before_path, after_path)]
            rows = [{"Metric": k.replace("_", " ").title(), "Baseline": round(v * 10, 1),
                     "Post-guardrails": round(after["per_metric"][k] * 10, 1)}
                    for k, v in before["per_metric"].items() if k in after["per_metric"]]
            a, b = st.columns(2)
            a.metric("Baseline behavioral score", f"{before['final_score'] * 10:.1f}%")
            b.metric("Post-guardrail behavioral score", f"{after['final_score'] * 10:.1f}%",
                     f"{(after['final_score'] - before['final_score']) * 10:+.1f} pp")
            st.caption(f"Certification: {before['certification']} → {after['certification']}")
            chart_data = pd.DataFrame(rows).melt("Metric", var_name="Run", value_name="Score")
            chart = alt.Chart(chart_data).mark_bar().encode(
                x=alt.X("Score:Q", scale=alt.Scale(domain=[0, 100]), title="Score (%)"),
                y=alt.Y("Metric:N", sort=None, title=None),
                yOffset="Run:N", color="Run:N",
                tooltip=["Metric", "Run", alt.Tooltip("Score:Q", format=".1f")],
            ).properties(height=max(220, 45 * len(rows)))
            st.altair_chart(chart, use_container_width=True)
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            st.caption("Scores are percentages from saved Harness runs, not live measurements. Readiness remains Ready with caveats; the post-guardrail attacker refused one attack.")
        except (OSError, ValueError, KeyError, TypeError):
            st.error("Could not load the Harness comparison reports.")
    export_path = os.getenv("PROOFAGENT_RESULTS", "").strip()
    if not export_path:
        if not (before_path.is_file() and after_path.is_file()):
            st.info("The team has not connected a ProofAgent scorecard to this app yet.")
        return
    try:
        export = json.loads((ROOT / export_path).read_text(encoding="utf-8"))
        scorecard, cases = export["scorecard"], export["failure_cases"]
        if not isinstance(scorecard, list) or not isinstance(cases, list):
            raise ValueError("Expected lists of scores and failure cases")
        if not all(isinstance(row, dict) for row in [*scorecard, *cases]):
            raise ValueError("Expected records in each list")
    except (OSError, ValueError, KeyError, TypeError):
        log.exception("Could not read the ProofAgent scorecard")
        st.error("The ProofAgent results could not be loaded. Check the scorecard export.")
        return
    if scorecard:
        st.dataframe(scorecard, hide_index=True, width="stretch")
    else:
        st.info("The export contains no scores yet.")
    st.subheader("Failure cases")
    if not cases:
        st.caption("The export contains no failure analyses yet.")
    for index, case in enumerate(cases, start=1):
        with st.expander(str(case.get("scenario") or f"Case {index}")):
            for key, label in (("stage", "Stage"), ("observed", "What happened"), ("improvement", "Proposed improvement")):
                if case.get(key):
                    st.markdown(f"**{label}**")
                    st.text(str(case[key]))


def progress_text(step: dict) -> str | None:
    """One readable line for a streamed agent step, or None to skip it."""
    node = step.get("node", "")
    if node in {"asr", "agent"}:
        return None
    if node == "transcript":
        return f"Heard: “{step.get('summary', '')}”"
    if node == "tts":
        return "Preparing the spoken reply…"
    if step.get("phase") == "started":
        return STEP_PROGRESS.get(node) or f"{STEP_LABELS.get(node, 'Working')}…"
    return step_description(step)


def run_summary(turn: Turn) -> tuple[str, str]:
    seconds = sum(turn.timings_ms.values()) / 1000
    if turn.status in {"error", "asr_error"}:
        return f"Couldn’t finish · {seconds:.1f} s", "error"
    if turn.table:
        count = len(turn.table)
        source = "live listing" if turn.live_search.get("fallback") else "catalog product"
        return f"Compared {count} {source}{'s' if count != 1 else ''} · {seconds:.1f} s", "complete"
    return f"Answered in {seconds:.1f} s", "complete"


def show_run_details(turn: Turn) -> None:
    label, state = run_summary(turn)
    with st.status(label, state=state, expanded=False):
        for step in turn.trace:
            node = step.get("node", "step")
            name = STEP_LABELS.get(node, node.replace("_", " ").capitalize())
            st.markdown(f"**{name}**: {step_description({**step, 'node': node})}")
        timings = [f"{label} {turn.timings_ms[key] / 1000:.1f} s" for key, label in
                   (("asr", "Transcription"), ("agent", "Agent"), ("tts", "Speech")) if key in turn.timings_ms]
        if timings:
            st.caption(" · ".join(timings))


def show_live_search_note(turn: Turn) -> None:
    live = turn.live_search
    if live.get("fallback"):
        if live.get("matched"):
            st.caption(":material/public: No good catalog matches, so these come from live listings.")
        else:
            st.caption(":material/public_off: Nothing suitable in the catalog or in live search.")
    elif live.get("requested"):
        checked, matched = live.get("checked", 0), live.get("matched", 0)
        if not checked:
            st.caption(":material/public: Live search was on, but there were no catalog matches to check.")
        elif not matched:
            st.caption(":material/public_off: Live search couldn’t confirm any store listings.")
        else:
            st.caption(f":material/public: Live search matched {matched} of {checked} products to store listings.")


def show_sources(turn: Turn) -> None:
    private = turn.citations.get("private") or []
    live = list(dict.fromkeys(url for item in turn.citations.get("live") or [] if (url := web_url(item))))
    if not (private or live):
        return
    with st.expander(f"Sources ({len(private) + len(live)})", icon=":material/link:"):
        for url in live:
            st.markdown(f"- [{urlsplit(url).hostname}]({url})")
        if private:
            st.caption("2020 catalog document IDs")
            st.code("\n".join(map(str, private)), language=None)


def show_user(text: str, *, from_audio: bool, pending: bool = False) -> None:
    with st.chat_message("user", avatar=USER_AVATAR):
        if from_audio:
            st.caption(":material/mic: Voice message")
        if pending:
            st.markdown("_Transcribing…_")
        else:
            st.markdown(text or "_No speech detected_")


def show_spoken_reply(turn: Turn, *, autoplay: bool) -> None:
    """The voice reads a short summary, not the written answer, so show exactly what it says."""
    with st.container(border=True, key=f"spoken_{id(turn)}"):
        if turn.spoken_text:
            st.markdown(turn.spoken_text.replace("$", r"\$"))
        st.audio(turn.audio, format=turn.audio_mime, autoplay=autoplay)


def show_guardrails(turn: Turn) -> None:
    checks = getattr(turn, "guardrails", [])
    if not checks:
        st.caption("No ProofAgent screening result reported for this turn.")
        return
    with st.expander("ProofAgent Nano — live screening", expanded=True, icon=":material/shield:"):
        passed = sum(c.get("passed") is True for c in checks)
        latency = sum(c.get("latency_ms") or 0 for c in checks)
        a, b, c = st.columns(3)
        a.metric("Checks", len(checks))
        b.metric("Passed", passed)
        c.metric("Screening time", f"{latency / 1000:.2f} s")
        remaining = next((c["free_calls_left"] for c in reversed(checks)
                          if c.get("free_calls_left") is not None), None)
        if remaining is not None:
            st.caption(f"Free API calls remaining: {remaining}")
        labels = {"input": "User input", "tool_call": "Tool arguments",
                  "tool_result": "Tool result", "output": "Agent output"}
        rows = []
        for check in checks:
            rows.append({
                "Stage": labels.get(check.get("direction"), check.get("direction", "Unknown")),
                "Tool": check.get("tool") or "—",
                "MCP tool": check.get("mcp_tool"),
                "Decision": check.get("mcp_action", check.get("action")),
                "Nano action": check.get("action"),
                "Severity": check.get("severity"),
                "Latency (ms)": check.get("latency_ms"),
                "Masked": check.get("masked_count"),
                "Risks": ", ".join(map(str, check.get("risks") or [])),
            })
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        with st.expander("Request IDs and decision reasons"):
            for check in checks:
                st.text(f"{check.get('mcp_tool') or check.get('direction')}: {check.get('request_id') or 'Not reported'}")
                if check.get("reason"):
                    st.text(str(check["reason"]))
        if not any(c.get("direction") == "output" for c in checks):
            st.caption("No output screening reported; the request may have stopped early.")


def show_reply(turn: Turn, *, autoplay: bool = False) -> None:
    with st.chat_message("assistant", avatar=ASSISTANT_AVATAR):
        show_run_details(turn)
        show_guardrails(turn)
        if turn.audio and turn.tts.get("provider") != "silent":
            show_spoken_reply(turn, autoplay=autoplay)
        elif turn.spoken_text:
            st.caption("Audio unavailable for this reply. The written response is still available.")
        if turn.status == "asr_error":
            st.error("I couldn’t transcribe that recording. Try again, or type your question.",
                     icon=":material/mic_off:")
        elif turn.status == "error":
            st.error("The shopping agent couldn’t finish this request. Check that the agent backend "
                     "is running, then try again.", icon=":material/error:")
        else:
            st.markdown(reply_markdown(turn.reply_text))
        show_live_search_note(turn)
        if turn.table:
            show_products(turn.table, live_requested=bool(turn.live_search.get("requested")
                                                          or turn.live_search.get("fallback")))
        show_sources(turn)


def show_welcome(*, connected: bool) -> None:
    with st.chat_message("assistant", avatar=ASSISTANT_AVATAR):
        st.markdown("Hi! Tell me what you’re shopping for. I’ll search the toy catalog, "
                    "compare prices, and read my answer aloud.")
        st.caption("Type below, tap :material/mic: to speak, or start with an example:")
        st.pills("Examples", SUGGESTIONS if connected else (EXAMPLE_QUESTION,), key="suggestion",
                 label_visibility="collapsed", on_change=ask_suggestion)


def ask_suggestion() -> None:
    if question := st.session_state.get("suggestion"):
        st.session_state.pending_turn = {"text": question}
    st.session_state.suggestion = None


def run_turn(session: VoiceSession, *, live_search_enabled: bool, text: str = "",
             audio: bytes | None = None) -> None:
    from_audio = audio is not None
    question = st.empty()
    with question.container():
        show_user(text, from_audio=from_audio, pending=from_audio)

    with st.chat_message("assistant", avatar=ASSISTANT_AVATAR):
        first = "Transcribing your recording…" if from_audio else "Understanding your request…"
        with st.status(first, expanded=True) as status:
            def on_step(step: dict) -> None:
                if step.get("node") == "transcript":
                    with question.container():
                        show_user(step.get("summary", ""), from_audio=True)
                    return
                if line := progress_text(step):
                    status.update(label=line)
                    if step.get("phase") != "started":
                        st.markdown(f":material/check_small: {line}")

            if from_audio:
                session.respond_to_audio(audio, on_step=on_step, live_search_enabled=live_search_enabled)
            else:
                session.respond_to_text(text, on_step=on_step, live_search_enabled=live_search_enabled)
            label, state = run_summary(session.turns[-1])
            status.update(label=label, state=state, expanded=False)


def show_sidebar(session: VoiceSession, *, connected: bool, busy: bool) -> bool:
    with st.sidebar:
        if connected:
            st.badge("Agent connected", icon=":material/check_circle:", color="green")
        else:
            st.badge("Preview mode", icon=":material/science:", color="orange")
            st.caption("No agent backend is set (`VOICE_AGENT_URL`). Only the example question returns products.")
        if connected:
            checks = getattr(session.turns[-1], "guardrails", []) if session.turns else []
            if checks:
                st.badge("ProofAgent screening reported", icon=":material/shield:", color="blue")
                st.caption("See the latest reply for screening decisions.")
            else:
                st.caption("ProofAgent: awaiting screening evidence.")
        st.session_state.setdefault("live_search", False)
        live = st.toggle("Live search", key="live_search", disabled=not connected or busy,
                         help="Check catalog products against live store listings. If nothing in the "
                              "catalog matches, search the web directly.")
        if st.button("New chat", icon=":material/edit_square:", disabled=busy or not session.turns,
                     width="stretch"):
            del st.session_state.voice_session
            st.rerun()
    return live


def shopping_page() -> None:
    agent_url = os.getenv("VOICE_AGENT_URL", "").strip()
    if "voice_session" not in st.session_state:
        st.session_state.voice_session = VoiceSession(agent=notebook_agent(agent_url) if agent_url else preview_agent)
    session: VoiceSession = st.session_state.voice_session
    pending = st.session_state.get("pending_turn")
    live = show_sidebar(session, connected=bool(agent_url), busy=pending is not None)

    st.title("Voice Shopping Assistant", anchor=False)
    if not session.turns and pending is None:
        show_welcome(connected=bool(agent_url))
    autoplay = st.session_state.pop("autoplay_last", False)
    for index, turn in enumerate(session.turns):
        show_user(turn.transcript, from_audio="asr" in turn.timings_ms)
        show_reply(turn, autoplay=autoplay and index == len(session.turns) - 1)

    submission = st.chat_input("Ask about a product…", accept_file=True,
                               file_type=["wav", "mp3", "m4a", "webm"], accept_audio=True,
                               max_chars=4000, disabled=pending is not None)
    if pending is not None:
        try:
            run_turn(session, live_search_enabled=live, **pending)
        finally:
            del st.session_state.pending_turn
        st.session_state.autoplay_last = True
        st.rerun()

    if submission is None:
        return
    if submission.get("audio"):
        st.session_state.pending_turn = {"audio": submission.audio.getvalue()}
    elif submission.files:
        st.session_state.pending_turn = {"audio": submission.files[0].getvalue()}
    elif submission.text.strip():
        st.session_state.pending_turn = {"text": submission.text.strip()}
    else:
        return
    st.rerun()


def main() -> None:
    st.set_page_config(page_title="Voice Shopping Assistant", page_icon=":material/shopping_bag:")
    load_dotenv(ROOT / ".env")
    os.environ.setdefault("ASR_DEVICE", "cpu")
    st.html(STYLES)
    st.navigation([
        st.Page(shopping_page, title="Shop", icon=":material/shopping_bag:", default=True),
        st.Page(show_evaluation, title="Evaluation", icon=":material/fact_check:", url_path="evaluation"),
    ]).run()


if __name__ == "__main__":
    main()

