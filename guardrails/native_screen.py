"""
Native ProofAgent deterministic screening for
conversational agent inputs and outputs.
"""

from proofagent_harness.session.screen import (
    ScreenContext,
    screen_events,
)

from proofagent_harness.session.events import SessionEvent


SCREEN_CONTEXT = ScreenContext()

ENABLED_DETECTORS = [
    "secrets",
    "pii",
]


def screen_text(text: str, direction: str = "input") -> dict:
    """
    Screen conversational text using native ProofAgent
    deterministic detectors.

    No LLM calls or API credits are required.
    """

    if direction not in ("input", "output"):
        raise ValueError("Invalid screening direction")

    event = SessionEvent(
        seq=1,
        kind="message",
        action="other",
        target=direction,
        content=text,
    )

    findings = screen_events(
        events=[event],
        ctx=SCREEN_CONTEXT,
        enabled=ENABLED_DETECTORS,
    )

    # Block detected credentials and personal information.
    # Do not expose matched sensitive values in the results.
    issues = [
        {
            "category": finding.category,
            "severity": finding.severity,
            "title": finding.title,
            "detector": "proofagent_native",
        }
        for finding in findings
    ]

    return {
        "passed": len(issues) == 0,
        "direction": direction,
        "findings": issues,
    }