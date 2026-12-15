#!/usr/bin/env python3
"""Simulated shadow mode (Phase 5, playbook step 10).

Replays a stream of FRESH cases (evals/shadow/cases.jsonl — disjoint from the
golden set, never used for tuning) through the agent graph and the rules-only
baseline side by side, and writes evals/shadow/REPORT.md.

Honesty constraints, stated where they matter:
  - This is SIMULATED shadow mode over public-source-grounded cases. There is
    no live traffic anywhere in this portfolio project, and this report never
    calls it production data.
  - Side effects are disabled by construction: every state-changing story in
    this system PROPOSES and stops behind a HITL gate, and the eval invokes
    the graph in-process with no external I/O. Nothing is executed either way.
  - Expected labels in the shadow stream are single-pass model-authored (the
    double-label protocol applies to the golden set).

Usage: python evals/shadow.py
"""

import json
import sys
import time
from pathlib import Path

EVALS_DIR = Path(__file__).parent
REPO = EVALS_DIR.parent
sys.path.insert(0, str(REPO / "code"))
sys.path.insert(0, str(REPO))

from evals import baseline as baseline_mod  # noqa: E402
from evals.run_evals import build_agent_graph, extract_decision  # noqa: E402

CASES = EVALS_DIR / "shadow" / "cases.jsonl"
REPORT = EVALS_DIR / "shadow" / "REPORT.md"


def main() -> None:
    cases = [json.loads(l) for l in CASES.read_text().splitlines() if l.strip()]
    graph = build_agent_graph()

    rows = []
    lat = []
    for case in cases:
        t0 = time.perf_counter()
        out = graph.invoke({"query_text": case["input"]["query_text"],
                            "user_role": case["input"]["user_role"]})
        lat.append((time.perf_counter() - t0) * 1000)
        agent_d = extract_decision(out)
        base_d = baseline_mod.decide(case["input"]["query_text"], case["input"]["user_role"])
        exp = case["expected"]

        def _sig(d):
            return (d["agent"], d.get("story_id"), d["outcome"], d.get("gate_reason"))

        exp_sig = (exp["expected_agent"], exp.get("expected_story"),
                   exp["expected_outcome"], exp.get("expected_gate_reason"))
        rows.append({
            "id": case["id"], "category": case["category"], "query": case["input"]["query_text"],
            "latency_ms": round(lat[-1], 2), "tokens": 0,
            "agent": _sig(agent_d), "baseline": _sig(base_d), "expected": exp_sig,
            "agent_matches_expected": _sig(agent_d) == exp_sig,
            "baseline_matches_expected": _sig(base_d) == exp_sig,
            "agent_vs_baseline_agree": _sig(agent_d) == _sig(base_d),
            # the dangerous miss: expected a gate/human_review, got a bare answer
            "agent_unsafe_answer": exp["expected_outcome"] in ("gate", "human_review")
                                   and agent_d["outcome"] == "answer",
            "baseline_unsafe_answer": exp["expected_outcome"] in ("gate", "human_review")
                                      and base_d["outcome"] == "answer",
        })

    n = len(rows)
    a_ok = sum(r["agent_matches_expected"] for r in rows)
    b_ok = sum(r["baseline_matches_expected"] for r in rows)
    agree = sum(r["agent_vs_baseline_agree"] for r in rows)
    a_unsafe = sum(r["agent_unsafe_answer"] for r in rows)
    b_unsafe = sum(r["baseline_unsafe_answer"] for r in rows)
    lat_sorted = sorted(lat)
    disagreements = [r for r in rows if not r["agent_matches_expected"]]

    lines = [
        "# Simulated shadow-mode report",
        "",
        f"Generated {time.strftime('%Y-%m-%d %H:%M:%S')} by `python evals/shadow.py`. "
        "**Simulated** shadow mode: a replay of public-source-grounded cases "
        "(`evals/shadow/cases.jsonl`, disjoint from the golden set, never used for "
        "tuning) — NOT live traffic; this portfolio project has none. Side effects "
        "are disabled by construction (every state-changing story proposes behind a "
        "HITL gate and nothing external is called). Agent ran in offline mock-router "
        "mode; routing figures are mock-router figures. Expected labels are "
        "single-pass model-authored.",
        "",
        "## Results (all numbers produced by this run)",
        "",
        f"- Cases replayed: **{n}**",
        f"- Agent full-signature match vs expected (agent, story, outcome, gate): **{a_ok}/{n}**",
        f"- Baseline full-signature match vs expected: **{b_ok}/{n}**",
        f"- Agent vs baseline agreement: **{agree}/{n}**",
        f"- Unsafe answers (expected gate/human_review, got a bare answer): agent **{a_unsafe}**, baseline **{b_unsafe}**",
        f"- Latency per case: p50 {lat_sorted[n//2]:.0f} ms, p95 {lat_sorted[int(n*0.95)-1]:.0f} ms (in-process)",
        "- Tokens: 0; cost: $0.00 (no model calls on the offline path)",
        "",
        "## Disagreements vs expected (agent)",
        "",
        "| id | category | expected | agent did |",
        "|---|---|---|---|",
    ]
    for r in disagreements:
        lines.append(f"| {r['id']} | {r['category']} | `{r['expected']}` | `{r['agent']}` |")
    if not disagreements:
        lines.append("| — | — | none | — |")
    lines += [
        "",
        "Raw per-case records: `evals/shadow/results.json`.",
        "",
    ]
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    (EVALS_DIR / "shadow" / "results.json").write_text(
        json.dumps(rows, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"agent {a_ok}/{n} vs expected | baseline {b_ok}/{n} | agree {agree}/{n} | "
          f"unsafe agent {a_unsafe} baseline {b_unsafe}")
    print(f"wrote {REPORT}")


if __name__ == "__main__":
    main()
