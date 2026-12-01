"""
Ingest ChatGPT-authored training and testing data (Requirement 4).

MSDS 442 Final Project, Phase 1.

Record content is authored externally in ChatGPT. This module does NOT author records. It
reads the raw ChatGPT JSON from data/_raw/, normalizes it (assigns and canonicalizes
entity IDs, strips whitespace, normalizes the "_agent" suffix on agent labels), enforces a
minimal schema, and writes the normalized layers to their canonical locations:

  data/<agent>/corpus.json   knowledge corpus per agent (retrieval)
  data/<agent>/eval.json     one eval row per Requirement 3 test assertion
  data/router/routing_train.json, routing_eval.json   labeled query -> agent pairs

Expected raw layout (mirrors the output):
  data/_raw/<agent>/corpus.json
  data/_raw/<agent>/eval.json
  data/_raw/router/routing_train.json
  data/_raw/router/routing_eval.json

If the raw data is missing, this script says so and stops with a nonzero exit. It never
fabricates record content.

Usage:
    python code/ingest_synthetic_data.py --raw data/_raw --out data/
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

_CODE_DIR = Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

import agents  # noqa: F401  (registers all five contracts)
from agent_contracts import AGENT_REGISTRY

MIN_CORPUS_RECORDS = 30

AGENTS = [
    "business_marketing",
    "data_science",
    "membership_fraud",
    "order_shipping",
    "product_recommendation",
]

# Required keys after normalization.
EVAL_KEYS = ["story_id", "input", "expected_agent", "expected_tool_call",
             "expected_output_shape", "pass_criteria"]

_SPEC_PATH = _CODE_DIR.parent / "docs" / "requirements" / "requirements_spec_extract.md"


class IngestError(Exception):
    """Raised when raw data is missing or violates the minimal schema."""


def load_rid_map() -> dict[str, str]:
    spec = _SPEC_PATH.read_text(encoding="utf-8")
    return {text.strip(): rid for rid, text in re.findall(r"\*\*([A-Z]{2}-R\d)\*\*\s+(.*)", spec)}


def agent_code(agent: str, rid_map: dict[str, str]) -> str:
    """Two-letter code shared by the agent's R-IDs, e.g. 'BM'."""
    contract = AGENT_REGISTRY[agent]
    return rid_map[contract.user_stories[0].responsibility].split("-")[0]


def read_json(path: Path) -> object:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: Path, payload: object) -> None:
    """Write UTF-8 JSON with 2-space indent and a trailing newline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def normalize_agent_label(value: object) -> str:
    """Normalize a ChatGPT agent label: strip whitespace and the '_agent' suffix.

    'order_shipping_agent' -> 'order_shipping'. The value is not validated here; the
    validator asserts the result is a real AgentName.
    """
    text = str(value).strip().lower().replace(" ", "_").replace("-", "_")
    if text.endswith("_agent"):
        text = text[: -len("_agent")]
    return text


def _strip_strings(obj: object) -> object:
    """Recursively strip whitespace from string values, leaving structure intact."""
    if isinstance(obj, str):
        return obj.strip()
    if isinstance(obj, list):
        return [_strip_strings(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _strip_strings(v) for k, v in obj.items()}
    return obj


def normalize_corpus(agent: str, records: object, code: str, errors: list[str]) -> list[dict]:
    if not isinstance(records, list):
        errors.append(f"{agent} corpus: expected a JSON list, got {type(records).__name__}")
        return []
    out: list[dict] = []
    for i, raw in enumerate(records):
        if not isinstance(raw, dict):
            errors.append(f"{agent} corpus[{i}]: record is not an object")
            continue
        rec = _strip_strings(raw)
        content = rec.get("content") or rec.get("text")
        if not content:
            errors.append(f"{agent} corpus[{i}]: missing non-empty 'content'")
            continue
        doc_id = str(rec.get("doc_id", "")).strip().upper()
        if not doc_id.startswith(f"{code}-CORP-"):
            doc_id = f"{code}-CORP-{i + 1:03d}"  # assign a canonical, prefixed id
        rec["doc_id"] = doc_id
        rec["content"] = content
        rec["source"] = f"data/{agent}/corpus.json"
        out.append(rec)
    return out


def normalize_eval(agent: str, rows: object, errors: list[str]) -> list[dict]:
    if not isinstance(rows, list):
        errors.append(f"{agent} eval: expected a JSON list, got {type(rows).__name__}")
        return []
    out: list[dict] = []
    for i, raw in enumerate(rows):
        if not isinstance(raw, dict):
            errors.append(f"{agent} eval[{i}]: row is not an object")
            continue
        row = _strip_strings(raw)
        if "expected_agent" in row:
            row["expected_agent"] = normalize_agent_label(row["expected_agent"])
        missing = [k for k in EVAL_KEYS if k not in row]
        if missing:
            errors.append(f"{agent} eval[{i}]: missing keys {missing}")
            continue
        out.append(row)
    return out


def normalize_routing(name: str, rows: object, errors: list[str]) -> list[dict]:
    if not isinstance(rows, list):
        errors.append(f"router/{name}: expected a JSON list, got {type(rows).__name__}")
        return []
    out: list[dict] = []
    for i, raw in enumerate(rows):
        if not isinstance(raw, dict):
            errors.append(f"router/{name}[{i}]: row is not an object")
            continue
        row = _strip_strings(raw)
        if "query" not in row:
            errors.append(f"router/{name}[{i}]: missing 'query'")
            continue
        label = row.get("expected_agent", row.get("label"))
        if label is None:
            errors.append(f"router/{name}[{i}]: missing 'expected_agent'/'label'")
            continue
        row["expected_agent"] = normalize_agent_label(label)
        row.pop("label", None)
        row["secondary"] = [normalize_agent_label(s) for s in row.get("secondary", [])]
        out.append(row)
    return out


def ingest(raw_dir: Path, out_dir: Path) -> None:
    rid_map = load_rid_map()

    present = [a for a in AGENTS if (raw_dir / a / "corpus.json").exists()]
    router_train = raw_dir / "router" / "routing_train.json"
    if not present and not router_train.exists():
        raise IngestError(
            f"No raw ChatGPT data found under {raw_dir}/. Expected files such as "
            f"{raw_dir}/<agent>/corpus.json, {raw_dir}/<agent>/eval.json, and "
            f"{raw_dir}/router/routing_train.json. Author the data in ChatGPT and place it "
            f"there, then re-run. Nothing was written."
        )

    errors: list[str] = []
    written: list[Path] = []

    for agent in AGENTS:
        code = agent_code(agent, rid_map)
        corpus_raw = raw_dir / agent / "corpus.json"
        eval_raw = raw_dir / agent / "eval.json"
        if not corpus_raw.exists():
            errors.append(f"{agent}: missing {corpus_raw}")
            continue
        corpus = normalize_corpus(agent, read_json(corpus_raw), code, errors)
        write_json(out_dir / agent / "corpus.json", corpus)
        written.append(out_dir / agent / "corpus.json")

        if not eval_raw.exists():
            errors.append(f"{agent}: missing {eval_raw}")
        else:
            ev = normalize_eval(agent, read_json(eval_raw), errors)
            write_json(out_dir / agent / "eval.json", ev)
            written.append(out_dir / agent / "eval.json")

    for name in ("routing_train.json", "routing_eval.json"):
        src = raw_dir / "router" / name
        if not src.exists():
            errors.append(f"router: missing {src}")
            continue
        rows = normalize_routing(name, read_json(src), errors)
        write_json(out_dir / "router" / name, rows)
        written.append(out_dir / "router" / name)

    for path in written:
        print(f"Wrote {path}")

    if errors:
        raise IngestError(
            f"{len(errors)} schema violation(s) during ingest:\n  " + "\n  ".join(errors)
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=Path("data/_raw"))
    parser.add_argument("--out", type=Path, default=Path("data"))
    args = parser.parse_args()

    try:
        ingest(args.raw, args.out)
    except IngestError as exc:
        print(f"INGEST FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
    print("Ingest complete.")


if __name__ == "__main__":
    main()
