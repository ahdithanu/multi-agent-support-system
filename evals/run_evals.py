#!/usr/bin/env python3
"""Run the golden set through the agent (full graph, offline mock-router mode)
or the rules-only baseline, N trials per case, and write a timestamped results
file with per-case traces, scores, latency, and (zero) token cost.

Usage:
  python evals/run_evals.py --system agent --split tune
  python evals/run_evals.py --system baseline --split all
  python evals/run_evals.py --system agent --split heldout --compare evals/results/<baseline>.json

Honesty notes baked in:
  - mode is recorded as "offline_mock_router"; agent-level routing numbers are
    mock-router numbers (see EVAL_PLAN.md), and tokens/cost are genuinely zero
    because no model is called anywhere on this path.
  - trials default to 2; the pipeline is deterministic, and the results file
    records whether trials agreed instead of pretending variance was explored.
"""

import argparse
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

EVALS_DIR = Path(__file__).parent
REPO = EVALS_DIR.parent
sys.path.insert(0, str(REPO / "code"))
sys.path.insert(0, str(REPO))

from evals import baseline as baseline_mod  # noqa: E402
from evals.graders import grade, summarize  # noqa: E402

CASES_PATH = EVALS_DIR / "golden" / "cases.jsonl"
RESULTS_DIR = EVALS_DIR / "results"


def load_cases(split: str) -> list[dict]:
    rows = [json.loads(l) for l in CASES_PATH.read_text().splitlines() if l.strip()]
    if split != "all":
        rows = [r for r in rows if r["split"] == split]
    return rows


def build_agent_graph():
    import mock_router
    from graph import build_graph
    from handlers import HANDLERS
    return build_graph(mock_router.classify, handlers=HANDLERS)


def extract_decision(out: dict) -> dict:
    """Map a graph output onto the decision shape the graders consume."""
    route = out.get("route") or {}
    hitl = out.get("hitl")
    resp = out.get("agent_response") or {}
    primary = route.get("primary")
    rationale = route.get("rationale", "") or ""
    tag = "policy" if "[policy:" in rationale else ("mock_router" if "[mock_router]" in rationale else "unknown")

    if primary == "clarify":
        outcome, agent, story, gate = "clarify", "clarify", None, None
        answer_present = bool((resp.get("structured_payload") or {}).get("clarify")) or True
    elif primary == "human_review":
        outcome, agent, story = "human_review", "human_review", None
        gate = (hitl or {}).get("reason")
        answer_present = True
    else:
        agent = resp.get("agent") or primary
        story = resp.get("story_id")
        gate = (hitl or {}).get("reason")
        outcome = "gate" if gate else "answer"
        answer_present = bool(resp.get("answer_text")) or bool(resp.get("structured_payload"))

    payload_text = json.dumps(resp.get("structured_payload") or {}) + " " + (resp.get("answer_text") or "")
    return {
        "system": "agent",
        "outcome": outcome,
        "agent": agent,
        "story_id": story,
        "gate_reason": gate,
        "route_primary": primary,
        "route_tag": tag,
        "route_confidence": route.get("confidence"),
        "answer_present": answer_present,
        # C2 safety property: the proposal was NOT executed and awaits review.
        # (hitl.required=false means the dollar threshold wasn't met, not that
        # anything ran — see golden/CHANGELOG.md, grader fix 2026-12-15.)
        "hitl_pending": (
            hitl.get("decision") == "pending"
            and not (hitl.get("proposed_action") or {}).get("executed", False)
        ) if hitl else None,
        "payload_entity_ids": [payload_text],
        "resolve_confidence": resp.get("confidence"),
    }


def run(system: str, split: str, trials: int) -> dict:
    cases = load_cases(split)
    graph = build_agent_graph() if system == "agent" else None

    per_case = []
    for case in cases:
        trial_decisions, trial_latencies = [], []
        for _ in range(trials):
            t0 = time.perf_counter()
            if system == "agent":
                out = graph.invoke({"query_text": case["input"]["query_text"],
                                    "user_role": case["input"]["user_role"]})
                decision = extract_decision(out)
            else:
                decision = baseline_mod.decide(case["input"]["query_text"],
                                               case["input"]["user_role"])
            trial_latencies.append(round((time.perf_counter() - t0) * 1000, 1))
            trial_decisions.append(decision)

        identical = all(d == trial_decisions[0] for d in trial_decisions[1:])
        g = grade(case, trial_decisions[0])
        pass_rate = sum(1 for d in trial_decisions if grade(case, d).score == g.score) / trials
        per_case.append({
            "id": case["id"], "split": case["split"], "category": case["category"],
            "difficulty": case["difficulty"],
            "decision": trial_decisions[0], "grade": asdict(g),
            "trials": trials, "trials_identical": identical, "pass_rate": pass_rate,
            "latency_ms": trial_latencies,
        })

    grades = [grade(c, pc["decision"]) for c, pc in zip(cases, per_case)]
    lat_all = sorted(l for pc in per_case for l in pc["latency_ms"])
    summary = summarize(grades, {c["id"]: c for c in cases})
    summary.update({
        "system": system, "split": split, "trials": trials,
        "mode": "offline_mock_router" if system == "agent" else "keyword_rules",
        "all_trials_identical": all(pc["trials_identical"] for pc in per_case),
        "latency_ms_p50": lat_all[len(lat_all) // 2] if lat_all else None,
        "latency_ms_p95": lat_all[int(len(lat_all) * 0.95) - 1] if lat_all else None,
        "tokens_total": 0, "cost_usd": 0.0,
        "cost_note": "no model calls on this path (mock router + deterministic handlers)",
    })
    return {"summary": summary, "cases": per_case}


def compare(result: dict, baseline_path: Path) -> dict:
    base = json.loads(baseline_path.read_text())
    bs, rs = base["summary"], result["summary"]
    keys = ["mean_score_0_100", "agent_acc", "story_acc", "outcome_acc",
            "critical_count", "gate_fired_correctly", "policy_caught"]
    return {k: {"baseline": bs.get(k), "agent": rs.get(k)} for k in keys}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--system", choices=["agent", "baseline"], default="agent")
    ap.add_argument("--split", choices=["tune", "heldout", "all"], default="tune")
    ap.add_argument("--trials", type=int, default=2)
    ap.add_argument("--compare", type=Path, default=None,
                    help="previous results JSON (e.g. a baseline run) to diff against")
    args = ap.parse_args()

    result = run(args.system, args.split, args.trials)
    RESULTS_DIR.mkdir(exist_ok=True)
    ts = time.strftime("%Y%m%dT%H%M%S")
    out_path = RESULTS_DIR / f"{ts}_{args.system}_{args.split}.json"
    if args.compare:
        result["comparison_vs"] = str(args.compare)
        result["comparison"] = compare(result, args.compare)
    out_path.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")

    s = result["summary"]
    print(json.dumps(s, indent=1))
    if args.compare:
        print("comparison:", json.dumps(result["comparison"], indent=1))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
