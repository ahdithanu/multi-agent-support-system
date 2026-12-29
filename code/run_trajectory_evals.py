"""Check the path each request takes through the compiled graph, not just its answer.

run_story_evals.py calls the handlers directly, so it never runs the graph and only
prints the gate. This runs the real graph with a checkpointer, reads the executed
nodes back out of the checkpoints with langchain-ai/agentevals, and compares path,
story and gate reason with the contract below.

Routing is pinned to each row's labelled agent, after the real policy pre-filter.
This therefore says nothing about router accuracy; run_router_evals.py does that.

Rows in KNOWN_DEFECTS are expected to fail (FINDINGS.md). One that starts passing
fails the run, so its entry has to be removed when the defect is fixed.

Run: pip install -r requirements-dev.txt && python code/run_trajectory_evals.py
"""
from __future__ import annotations

import json
import pathlib
import sys

_CODE = pathlib.Path(__file__).resolve().parent
if str(_CODE) not in sys.path:
    sys.path.insert(0, str(_CODE))
_ROOT = _CODE.parent

from agentevals.graph_trajectory.strict import graph_trajectory_strict_match
from agentevals.graph_trajectory.utils import extract_langgraph_trajectory_from_snapshots
from langgraph.checkpoint.memory import InMemorySaver

import agents  # noqa: F401  - registers the five agent contracts
from graph import SPECIALIST_AGENTS, build_graph
from handlers import HANDLERS
from router import policy_prefilter
from state_schema import RouteDecision, initial_state

# The gate each story stops at, from the README. Stories absent here must not stop.
STORY_GATES = {
    "OS-2": "warranty_exception",
    "OS-3": "inventory_commitment",
    "MF-1": "account_lockdown",
    "MF-3": "dispute_adjudication",
    "BM-2": "customer_facing_publish",
    "PR-3": "customer_facing_publish",
    "DS-3": "medical_adjacent_query",
}

# These two gate only on some records. The row's own label says which.
CONDITIONAL_GATES = {"MF-1": "requires_approval", "DS-3": "medical_language_detected"}

# Row id -> defect number in FINDINGS.md.
KNOWN_DEFECTS = {
    "refund_with_order_id": 6,
    "refund_no_order_id": 6,
    "business_marketing-6": 7,
    "business_marketing-8": 7,
}


def expected_gate(story_id: str, payload: dict) -> str | None:
    label = CONDITIONAL_GATES.get(story_id)
    if label and not payload[label]:
        return None
    return STORY_GATES.get(story_id)


def load_rows() -> list[dict]:
    rows = []
    for agent in SPECIALIST_AGENTS:
        for i, r in enumerate(json.loads((_ROOT / f"data/{agent}/eval.json").read_text())):
            rows.append({"id": f"{agent}-{i}", "agent": agent,
                         "story_id": r["story_id"], "query": r["input"],
                         "gate": expected_gate(r["story_id"],
                                               r["expected"]["structured_payload"])})
    for p in json.loads((_ROOT / "data/router/trajectory_probes.json").read_text()):
        rows.append({**p, "gate": STORY_GATES.get(p["story_id"])})
    return rows


def run_row(row: dict) -> list[str]:
    """Run one row through a fresh graph and return what did not match."""
    def classify(state):
        match = policy_prefilter(state["query_text"])
        if match is not None:
            return RouteDecision(primary=match.target, confidence=0.99, secondary=[],
                                 rationale=f"[policy:{match.reason}]")
        return RouteDecision(primary=row["agent"], confidence=1.0, secondary=[],
                             rationale="[pinned]")

    graph = build_graph(classify, handlers=HANDLERS, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": row["id"]}}
    final = graph.invoke(initial_state(
        trace_id=row["id"], session_id="trajectory", user_id="U-EVAL",
        user_role="member", query_text=row["query"]), config)
    # agentevals 0.0.9 indexes values["messages"][-1], and this project's message list
    # is always empty. Only the executed nodes are needed, so the values are dropped.
    snapshots = [s._replace(values={}) for s in graph.get_state_history(config)]
    actual = extract_langgraph_trajectory_from_snapshots(snapshots)["outputs"]

    gate = row["gate"]
    path = ["__start__", "entry", "router", row["agent"]]
    if gate:
        path += ["human_review", "await_review", "__interrupt__"]
    expected = {"inputs": [], "results": [], "steps": [path]}

    failures = []
    if not graph_trajectory_strict_match(outputs=actual, reference_outputs=expected)["score"]:
        failures.append(f"path {actual['steps']}, expected {[path]}")
    story = (final.get("agent_response") or {}).get("story_id")
    if story != row["story_id"]:
        failures.append(f"story {story}, expected {row['story_id']}")
    # MF-1 and DS-3 fill in a reason even when the gate does not fire.
    reason = final["hitl"]["reason"] if final["hitl"]["required"] else None
    if reason != gate:
        failures.append(f"gate {reason}, expected {gate}")
    return failures


def main() -> int:
    counts = {"PASS": 0, "FAIL": 0, "KNOWN DEFECT": 0, "UNEXPECTED PASS": 0}
    for row in load_rows():
        failures = run_row(row)
        if row["id"] in KNOWN_DEFECTS:
            status = "KNOWN DEFECT" if failures else "UNEXPECTED PASS"
        else:
            status = "FAIL" if failures else "PASS"
        counts[status] += 1
        if status != "PASS":
            print(f"[{status}] {row['id']}: {row['query']}")
            for f in failures:
                print(f"    {f}")
    print(", ".join(f"{n} {k.lower()}" for k, n in counts.items()))
    return 1 if counts["FAIL"] or counts["UNEXPECTED PASS"] else 0


if __name__ == "__main__":
    sys.exit(main())
