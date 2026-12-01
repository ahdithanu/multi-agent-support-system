"""Phase 3 verification: run every eval row for all 15 user stories.

Each row is dispatched through the agent's story selector and its handler, then
checked on two axes: the selector chose the story the row was written for, and
the handler returned the exact structured_payload recorded in the agent's
eval.json. HITL state is reported so gate behaviour is visible per row.

Run: python code/run_story_evals.py
"""
from __future__ import annotations

import json
import pathlib
import sys

_CODE = pathlib.Path(__file__).resolve().parent
if str(_CODE) not in sys.path:
    sys.path.insert(0, str(_CODE))
_ROOT = _CODE.parent

from handlers import HANDLERS, select_story
from state_schema import initial_state
import agents  # noqa: F401

AGENTS = [
    ("order_shipping", "support_agent"),
    ("membership_fraud", "trust_safety_analyst"),
    ("business_marketing", "marketing_specialist"),
    ("data_science", "data_analyst"),
    ("product_recommendation", "member"),
]


def main() -> int:
    total = passed = 0
    for agent, role in AGENTS:
        rows = json.loads((_ROOT / f"data/{agent}/eval.json").read_text())
        print(f"\n=== {agent} ===")
        for i, row in enumerate(rows):
            want = row["story_id"]
            state = initial_state(
                query_text=row["input"], user_role=role, user_id="U-EVAL",
                trace_id=f"{agent}-{i}", session_id="phase3-eval",
            )
            sid = select_story(agent, row["input"])
            resp, hitl, docs, tools = HANDLERS[agent](state)

            failures = []
            if sid != want:
                failures.append(f"selected {sid}, expected {want}")
            if resp["structured_payload"] != row["expected"]["structured_payload"]:
                failures.append("structured_payload mismatch")
            if not resp["citations"]:
                failures.append("no citation returned")

            gate = "gated" if (hitl and hitl["required"]) else "no gate"
            status = "PASS" if not failures else "FAIL"
            cite = resp["citations"][0] if resp["citations"] else "none"
            print(f"  [{status}] {want} cite={cite} conf={resp['confidence']} {gate}")
            for f in failures:
                print(f"         {f}")
            total += 1
            passed += not failures

    print(f"\n{passed}/{total} eval rows pass")
    return passed, total


if __name__ == "__main__":
    _p, _t = main()
    sys.exit(0 if _p == _t else 1)
