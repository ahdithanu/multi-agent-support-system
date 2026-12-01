"""
Referential integrity check across generated data (Requirement 4).

MSDS 442 Final Project, Phase 1.

Synthetic data that does not hang together is worse than no data, because the eval suite
passes against records that do not exist. This module enforces:

  - Every corpus has at least MIN_CORPUS_RECORDS records.
  - Every entity ID referenced in an eval row exists in that agent's corpus.
  - Every eval row's `expected_agent` is one of the five registered agents.
  - Every eval row maps to a story_id present in AGENT_REGISTRY.
  - Every routing_train label is a valid route target.
  - At least one ambiguous multi-intent example exists in routing_train.

Conventions (produced by ingest_synthetic_data.py):
  - corpus record: {doc_id, content, source, entities?: [id, ...]}
  - eval row: {story_id, input, expected_agent, expected_tool_call,
               expected_output_shape, pass_criteria, entities?: [id, ...]}
  - routing row: {query, expected_agent, secondary: [agent, ...]}; multi-intent means a
    non-empty `secondary`.

Usage:
    python code/validate_data.py --data data/
Exit code 0 on pass, 1 on any violation.
"""

from __future__ import annotations

import argparse
import json
import sys
import typing
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

import agents  # noqa: F401  (registers all five contracts)
from agent_contracts import AGENT_REGISTRY, all_user_stories
from state_schema import AgentName, RouteTarget

MIN_CORPUS_RECORDS = 30

AGENTS = [
    "business_marketing",
    "data_science",
    "membership_fraud",
    "order_shipping",
    "product_recommendation",
]

VALID_AGENT_NAMES = set(typing.get_args(AgentName))
VALID_ROUTE_TARGETS = set(typing.get_args(RouteTarget))
STORY_IDS = {s.story_id for s in all_user_stories()}


def _load(path: Path, violations: list[str]) -> object | None:
    if not path.exists():
        violations.append(f"missing file: {path}")
        return None
    try:
        with path.open(encoding="utf-8") as fh:
            return json.load(fh)
    except json.JSONDecodeError as exc:
        violations.append(f"invalid JSON in {path}: {exc}")
        return None


def _corpus_ids(records: list[dict]) -> set[str]:
    """The universe of entity IDs a corpus defines: each doc_id plus any `entities`."""
    ids: set[str] = set()
    for rec in records:
        if isinstance(rec, dict):
            if rec.get("doc_id"):
                ids.add(str(rec["doc_id"]))
            ents = rec.get("entities")
            if isinstance(ents, list):
                ids.update(str(e) for e in ents)
            elif isinstance(ents, dict):
                ids.update(str(v) for v in ents.values())
    return ids


def validate(data_dir: Path) -> list[str]:
    """Return a list of violation strings. Empty list means the data is clean."""
    violations: list[str] = []

    for agent in AGENTS:
        corpus = _load(data_dir / agent / "corpus.json", violations)
        eval_rows = _load(data_dir / agent / "eval.json", violations)

        corpus_ids: set[str] = set()
        if isinstance(corpus, list):
            if len(corpus) < MIN_CORPUS_RECORDS:
                violations.append(
                    f"{agent} corpus has {len(corpus)} records, need >= {MIN_CORPUS_RECORDS}"
                )
            for i, rec in enumerate(corpus):
                if not isinstance(rec, dict) or not rec.get("doc_id") or not rec.get("content"):
                    violations.append(f"{agent} corpus[{i}] missing doc_id or content")
            corpus_ids = _corpus_ids(corpus)
        elif corpus is not None:
            violations.append(f"{agent} corpus is not a JSON list")

        if isinstance(eval_rows, list):
            for i, row in enumerate(eval_rows):
                if not isinstance(row, dict):
                    violations.append(f"{agent} eval[{i}] is not an object")
                    continue
                exp = row.get("expected_agent")
                # Catches an un-normalized ChatGPT "_agent" suffix, which fails the literal.
                if exp not in VALID_AGENT_NAMES:
                    violations.append(
                        f"{agent} eval[{i}] expected_agent {exp!r} is not a valid AgentName"
                    )
                sid = row.get("story_id")
                if sid not in STORY_IDS:
                    violations.append(f"{agent} eval[{i}] story_id {sid!r} not in AGENT_REGISTRY")
                for ent in row.get("entities", []) or []:
                    if str(ent) not in corpus_ids:
                        violations.append(
                            f"{agent} eval[{i}] references entity {ent!r} absent from its corpus"
                        )
        elif eval_rows is not None:
            violations.append(f"{agent} eval is not a JSON list")

    train = _load(data_dir / "router" / "routing_train.json", violations)
    if isinstance(train, list):
        multi_intent = 0
        for i, row in enumerate(train):
            if not isinstance(row, dict):
                violations.append(f"routing_train[{i}] is not an object")
                continue
            label = row.get("expected_agent")
            if label not in VALID_ROUTE_TARGETS:
                violations.append(
                    f"routing_train[{i}] label {label!r} is not a valid route target"
                )
            secondary = row.get("secondary", []) or []
            for s in secondary:
                if s not in VALID_ROUTE_TARGETS:
                    violations.append(
                        f"routing_train[{i}] secondary {s!r} is not a valid route target"
                    )
            if secondary:
                multi_intent += 1
        if multi_intent == 0:
            violations.append("routing_train has no ambiguous multi-intent example (non-empty secondary)")
    elif train is not None:
        violations.append("routing_train is not a JSON list")

    return violations


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args()

    violations = validate(args.data)
    for v in violations:
        print(f"FAIL: {v}", file=sys.stderr)
    print(f"{len(violations)} violation(s)")
    sys.exit(1 if violations else 0)


if __name__ == "__main__":
    main()
