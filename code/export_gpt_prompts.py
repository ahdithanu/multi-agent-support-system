"""
Export paste-ready ChatGPT prompts for Requirement 4 data authoring.

MSDS 442 Final Project, Phase 1 (Requirements Analysis).

Wraps each context packet from export_gpt_context.py with a precise output-format
specification, so a single paste into ChatGPT returns JSON that drops directly into
data/_raw/<agent>/corpus.json and eval.json, or data/_raw/router/routing_train.json and
routing_eval.json, ready for code/ingest_synthetic_data.py. This module authors no record
content itself; it only specifies the shape ChatGPT's output must take.

Run from the repository root:
    python code/export_gpt_prompts.py
"""

from __future__ import annotations

import os
import sys

_CODE_DIR = os.path.dirname(os.path.abspath(__file__))
if _CODE_DIR not in sys.path:
    sys.path.insert(0, _CODE_DIR)

import agents  # noqa: F401  (import triggers registration of all five contracts)
from agent_contracts import AGENT_REGISTRY, AgentContract
from export_gpt_context import (
    AGENT_ORDER,
    agent_code,
    entity_ids,
    load_rid_map,
    render_agent,
    render_router,
)

_REPO_ROOT = os.path.dirname(_CODE_DIR)
_OUT_DIR = os.path.join(_REPO_ROOT, "data", "_raw", "prompts")

MIN_CORPUS_RECORDS = 30
MAX_CORPUS_RECORDS = 50


def agent_output_spec(contract: AgentContract, code: str, ids: list[str]) -> str:
    story_ids = ", ".join(s.story_id for s in contract.user_stories)
    if ids:
        entity_line = (
            "Every identifier field listed above must appear as a concrete, realistic "
            "value (not \"TBD\" or \"example\") in the `entities` object of several "
            "records, using plausible formats, for example an order_id like "
            '"ORD-58213" or a sku like "SKU-BIKE-PLUS-BLK".'
        )
        eval_entities_line = (
            "  \"entities\": [\"<id value>\", ...],  // every value here MUST also appear "
            "as a value inside some corpus.json record's \"entities\" object\n"
        )
    else:
        entity_line = "This agent has no required identifier fields; omit `entities` or leave it empty."
        eval_entities_line = "  \"entities\": [],\n"

    return f"""\
## Output format

Return exactly two fenced JSON code blocks and nothing else besides them: one labeled
corpus.json, one labeled eval.json. Valid JSON only: no comments, no trailing commas,
UTF-8 text, no placeholder or Lorem Ipsum content. Every record must be a realistic,
Velora-specific fact this agent could plausibly retrieve or evaluate against.

### corpus.json

A JSON array of {MIN_CORPUS_RECORDS} to {MAX_CORPUS_RECORDS} objects, each shaped as:

```
{{
  "doc_id": "{code}-CORP-001",   // prefix {code}-CORP-, sequential, zero-padded to 3 digits
  "content": "<1 to 4 sentences of realistic knowledge-base content this agent retrieves>",
  "entities": {{ "<field_name>": "<concrete value>", ... }}
}}
```

{entity_line}

### eval.json

A JSON array of exactly 3 objects, one per story ({story_ids}), each shaped as:

```
{{
  "story_id": "<one of {story_ids}>",
  "input": "<a realistic user query or agent-input scenario for that story>",
  "expected_agent": "{contract.name}",
{eval_entities_line}  "expected_tool_call": "<the tool from that story's Tools list that fires>",
  "expected_output_shape": "<restate that story's Output schema>",
  "pass_criteria": "<restate that story's Test assertion>"
}}
```

Vary the three `input` scenarios across the story set: do not reuse the same customer
name, order, or phrasing twice.
"""


def router_output_spec() -> str:
    agent_names = ", ".join(AGENT_ORDER)
    return f"""\
## Output format

Return exactly two fenced JSON code blocks and nothing else besides them: one labeled
routing_train.json, one labeled routing_eval.json. Valid JSON only: no comments, no
trailing commas, UTF-8 text.

### routing_train.json

A JSON array of 40 to 60 objects, each shaped as:

```
{{
  "query": "<a realistic member or employee message>",
  "expected_agent": "<one of: {agent_names}>",
  "secondary": []   // other agent names this query also touches; non-empty ONLY for
                     // deliberately ambiguous multi-intent queries
}}
```

At least 6 of these rows must carry a non-empty `secondary`, representing genuinely
ambiguous multi-intent queries. Example: "my bike arrived damaged and I want my money
back" is primarily order_shipping (damage claim) but also touches membership_fraud
(refund dispute), so `expected_agent` is `"order_shipping"` and `secondary` is
`["membership_fraud"]`. Invent several distinct ambiguous scenarios like this across
different agent pairs, not five variations of the same one. Vary phrasing, member versus
employee voice, and directness across all rows.

### routing_eval.json

A JSON array of 15 to 20 objects in the same shape as routing_train.json, held out from
the training set, with at least 2 multi-intent examples.
"""


def build_agent_prompt(name: str, rid_map: dict[str, str]) -> str:
    contract = AGENT_REGISTRY[name]
    code = agent_code(contract, rid_map)
    ids = entity_ids(contract)
    header = (
        f"Paste this entire message into ChatGPT. Save its two JSON outputs as "
        f"data/_raw/{name}/corpus.json and data/_raw/{name}/eval.json.\n\n"
        "---\n\n"
    )
    return header + render_agent(contract, rid_map) + "\n" + agent_output_spec(contract, code, ids)


def build_router_prompt(rid_map: dict[str, str]) -> str:
    header = (
        "Paste this entire message into ChatGPT. Save its two JSON outputs as "
        "data/_raw/router/routing_train.json and data/_raw/router/routing_eval.json.\n\n"
        "---\n\n"
    )
    return header + render_router(rid_map) + "\n" + router_output_spec()


def main() -> None:
    os.makedirs(_OUT_DIR, exist_ok=True)
    rid_map = load_rid_map()

    written: list[str] = []
    for name in AGENT_ORDER:
        path = os.path.join(_OUT_DIR, f"{name}.md")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(build_agent_prompt(name, rid_map))
        written.append(path)

    router_path = os.path.join(_OUT_DIR, "router.md")
    with open(router_path, "w", encoding="utf-8") as fh:
        fh.write(build_router_prompt(rid_map))
    written.append(router_path)

    for path in written:
        print(f"Wrote {path}")


if __name__ == "__main__":
    main()
