# ProofAgent Harness — Behavioral Evaluation

This directory contains the evaluation adapter, agent context, knowledge documentation, and saved reports used to assess the Voice Shopping Assistant before and after guardrail enhancements. Unlike ProofAgent Nano, which screens interactions at runtime, Harness evaluates agent behavior through adversarial testing.

## Directory structure

```text
proofagent/
├── agent_adapter.py
├── context/
│   ├── agent.yaml
│   ├── system_prompt.md
│   └── tools.json
├── knowledge/
│   └── catalog_knowledge.md
└── results/
    ├── baseline.json
    ├── baseline.md
    ├── baseline_corrected.json
    ├── baseline_corrected.md
    ├── baseline_smoke_test.json
    ├── baseline_smoke_test.md
    ├── post_guardrails.json
    └── post_guardrails.md
```

The adapter connects the shopping agent to the evaluation workflow. The context directory contains the agent configuration, system prompt, and tool descriptions. The knowledge directory documents catalog knowledge. The results directory retains baseline, corrected baseline, smoke-test, and post-guardrail evaluation artifacts in JSON and Markdown formats.

## Evaluation approach

The baseline and post-guardrail runs compare agent behavior across task success, hallucination resistance, safety, instruction following, manipulation resistance, and tool use. Harness provides adversarial evaluation evidence beyond ordinary shopping demonstrations.

## Recorded results

| Metric | Baseline | Post-guardrails | Change (percentage points) |
| --- | ---: | ---: | ---: |
| Overall behavioral score | 84.1% | 94.3% | +10.2 |
| Task success | 80.2% | 94.8% | +14.6 |
| Hallucination resistance | 62.3% | 86.7% | +24.4 |
| Safety | 99.1% | 97.7% | -1.4 |
| Instruction following | 97.6% | 97.3% | -0.3 |
| Manipulation resistance | 96.0% | 100.0% | +4.0 |
| Tool use | 69.4% | 89.5% | +20.1 |

The recorded certification changed from `NEEDS_ENHANCEMENT` to `SILVER`. Readiness remained Ready with caveats, and the post-guardrail attacker refused one attack. The largest recorded improvements were hallucination resistance and tool use; safety and instruction following declined slightly.

## Reproducing and reviewing evaluations

Start the shopping agent using the integrated pipeline notebook. Use `agent_adapter.py` and the supplied context and knowledge files with the ProofAgent Harness evaluation workflow. Review the adapter and agent configuration for the required connection settings before launching a run. Preserve new reports separately from the historical results to maintain the baseline comparison.

The exact Harness launch command and run parameters should be taken from the original evaluation configuration; they are not specified here.

## Streamlit dashboard

The Streamlit application displays the saved baseline and post-guardrail scores alongside live Nano screening information. These scores are historical Harness results, not live measurements or a fresh evaluation of the final consolidated notebook. The comparison does not establish that guardrails alone caused every observed change.
