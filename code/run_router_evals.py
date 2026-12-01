"""
Phase 2 router verification.

Two separately reported numbers, because they mean different things:

1. data/router/routing_policy.json (12 rows). A HARD GATE on the four hard
   requirements. Rules 1 and 2 are decided by the deterministic pre-filter; rule 3 is
   decided by the model's calibrated confidence. Anything below 12/12 is a failure, not
   a score. Held out: no row in this file appears in the router prompt.

2. data/router/routing_eval.json (18 rows). Specialist routing ACCURACY. Primary-route
   accuracy is the headline number; exact match (primary plus secondary set) is
   reported alongside it because multi-intent handling is a stated requirement.

Run: python3 code/run_router_evals.py            (both)
     python3 code/run_router_evals.py --offline  (pre-filter only, no API key needed)
"""

from __future__ import annotations

import json
import os
import pathlib
import sys

_CODE_DIR = pathlib.Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))
_ROOT = _CODE_DIR.parent

from router import CLARIFY_THRESHOLD, classify, policy_prefilter  # also loads .env
from state_schema import initial_state


def preflight(offline: bool) -> None:
    """Fail with a useful message rather than 18 identical auth errors."""
    if offline:
        return
    key = os.environ.get("OPENAI_API_KEY", "")
    if not key:
        raise SystemExit(
            "OPENAI_API_KEY is not set and no .env supplied one.\n"
            "  Write a real key to .env (it is gitignored):\n"
            "    printf 'OPENAI_API_KEY=sk-...\\n' > .env\n"
            "  Or run the pre-filter gate only:  python3 code/run_router_evals.py --offline"
        )
    if "YOUR" in key.upper() or "REPLACE" in key.upper():
        raise SystemExit(
            f"OPENAI_API_KEY looks like a placeholder (len={len(key)}). "
            "Substitute the real key in .env."
        )

POLICY_PATH = _ROOT / "data/router/routing_policy.json"
EVAL_PATH = _ROOT / "data/router/routing_eval.json"
TRAIN_PATH = _ROOT / "data/router/routing_train.json"


def _load(p: pathlib.Path) -> list[dict]:
    with p.open(encoding="utf-8") as fh:
        return json.load(fh)


def _state(query: str, i: int):
    return initial_state(
        trace_id=f"router-eval-{i}",
        session_id="router-eval",
        user_id="eval-harness",
        user_role="member",
        query_text=query,
    )


def check_contamination() -> None:
    """The policy set must not appear in the prompt. Assert it, do not assume it."""
    train = {r["query"].strip().lower() for r in _load(TRAIN_PATH)}
    policy = {r["query"].strip().lower() for r in _load(POLICY_PATH)}
    overlap = train & policy
    status = "CLEAN" if not overlap else f"CONTAMINATED: {len(overlap)} shared rows"
    print(f"Held-out check: routing_train n={len(train)}, routing_policy n={len(policy)} -> {status}")
    if overlap:
        raise SystemExit("Policy rows leaked into the few-shot prompt; results invalid.")


def run_policy_gate(offline: bool = False) -> tuple[int, int]:
    """Hard gate. Rules 1-3 must be 12/12."""
    rows = _load(POLICY_PATH)
    print(f"\n=== HARD GATE: routing_policy.json ({len(rows)} rows) ===")
    passed = 0
    by_reason: dict[str, list[bool]] = {}

    for i, row in enumerate(rows, 1):
        want = row["expected_agent"]
        reason = row["policy_reason"]

        if offline:
            match = policy_prefilter(row["query"])
            if match is not None:
                got, conf, detail = match.target, 0.99, f"prefilter:{match.reason}"
            elif reason == "low_confidence":
                got, conf, detail = "SKIPPED", 0.0, "needs model confidence"
            else:
                got, conf, detail = "clarify", 0.0, "prefilter did not fire"
        else:
            d = classify(_state(row["query"], i))
            got, conf, detail = d["primary"], d["confidence"], d["rationale"][:60]

        ok = got == want
        if got == "SKIPPED":
            ok = None
        else:
            by_reason.setdefault(reason, []).append(ok)
            passed += int(ok)

        tag = "SKIP" if ok is None else ("PASS" if ok else "FAIL")
        print(f"  [{tag}] {reason:28} want={want:12} got={got:12} conf={conf:.2f}")
        if ok is False:
            print(f"         query: {row['query'][:88]}")
            print(f"         why:   {detail}")

    total = len([r for r in rows if not (offline and r["policy_reason"] == "low_confidence")])
    print(f"\n  Policy gate: {passed}/{total}" + ("  (offline subset)" if offline else ""))
    for reason, results in sorted(by_reason.items()):
        print(f"    {reason:28} {sum(results)}/{len(results)}")
    return passed, total


def run_accuracy() -> tuple[int, int, int]:
    """Specialist routing accuracy on the held-out eval set."""
    rows = _load(EVAL_PATH)
    print(f"\n=== ACCURACY: routing_eval.json ({len(rows)} rows) ===")
    primary_ok = exact_ok = 0

    for i, row in enumerate(rows, 1):
        want = row["expected_agent"]
        want_sec = set(row.get("secondary", []))
        d = classify(_state(row["query"], i))
        got, got_sec = d["primary"], set(d["secondary"])

        p_ok = got == want
        e_ok = p_ok and got_sec == want_sec
        primary_ok += int(p_ok)
        exact_ok += int(e_ok)

        tag = "PASS" if p_ok else "FAIL"
        multi = f"  secondary want={sorted(want_sec) or '[]'} got={sorted(got_sec) or '[]'}" if (want_sec or got_sec) else ""
        print(f"  [{tag}] want={want:22} got={got:22} conf={d['confidence']:.2f}{multi}")
        if not p_ok:
            print(f"         query: {row['query'][:88]}")
            print(f"         why:   {d['rationale'][:100]}")

    n = len(rows)
    print(f"\n  Primary accuracy: {primary_ok}/{n} ({100*primary_ok/n:.1f}%)")
    print(f"  Exact match (primary + secondary): {exact_ok}/{n} ({100*exact_ok/n:.1f}%)")
    return primary_ok, exact_ok, n


def main() -> int:
    offline = "--offline" in sys.argv
    print(f"Router verification (clarify threshold {CLARIFY_THRESHOLD})")
    preflight(offline)
    check_contamination()

    p_pass, p_total = run_policy_gate(offline=offline)
    if offline:
        print("\nOffline mode: pre-filter only. Rule 3 and the accuracy set need a live model.")
        return 0 if p_pass == p_total else 1

    a_pass, a_exact, a_total = run_accuracy()

    gate_ok = p_pass == p_total
    print("\n" + "=" * 62)
    print(f"  HARD GATE (routing_policy.json):  {p_pass}/{p_total}  "
          f"{'PASS' if gate_ok else 'FAIL - blocking'}")
    print(f"  ACCURACY  (routing_eval.json):    {a_pass}/{a_total} primary, "
          f"{a_exact}/{a_total} exact")
    print("=" * 62)
    return 0 if gate_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
