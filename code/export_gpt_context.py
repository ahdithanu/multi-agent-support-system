"""
Export ChatGPT context packets for Requirement 4 data authoring.

MSDS 442 Final Project, Phase 1 (Requirements Analysis).

Reads agent_contracts.AGENT_REGISTRY and writes one paste-ready Markdown context packet
per agent to data/_raw/context/<agent>.md, plus a router packet. These packets are the
only input ChatGPT needs to author corpus records, routing examples, and eval rows that
stay consistent with the agent contracts. They contain no repository internals.

Run from the repository root:
    python code/export_gpt_context.py
"""

from __future__ import annotations

import os
import re
import sys

_CODE_DIR = os.path.dirname(os.path.abspath(__file__))
if _CODE_DIR not in sys.path:
    sys.path.insert(0, _CODE_DIR)

import agents  # noqa: F401  (import triggers registration of all five contracts)
from agent_contracts import AGENT_REGISTRY, AgentContract, UserStory

_REPO_ROOT = os.path.dirname(_CODE_DIR)
_SPEC_PATH = os.path.join(_REPO_ROOT, "docs", "requirements", "requirements_spec_extract.md")
_OUT_DIR = os.path.join(_REPO_ROOT, "data", "_raw", "context")

AGENT_ORDER = [
    "business_marketing",
    "data_science",
    "membership_fraud",
    "order_shipping",
    "product_recommendation",
]

# One line per agent on what distinguishes it from the other four, for router routing.
DISTINGUISHERS = {
    "business_marketing":
        "Route here for marketing campaigns, promotions, segmentation, ROI, content "
        "strategy, and brand performance; not a customer's own order or account.",
    "data_science":
        "Route here for fitness and performance data insights, analytics methods, "
        "personalized metrics, and form-check video, not for purchases or shipping.",
    "membership_fraud":
        "Route here for account security, login and verification, membership and "
        "benefits, secure payment, and billing disputes.",
    "order_shipping":
        "Route here for order status, shipping, tracking, returns, warranty, and "
        "inventory or fulfillment questions.",
    "product_recommendation":
        "Route here for product recommendations, features, compatibility, availability, "
        "and cross-sell bundles, not for the status of an order already placed.",
}

# Matches identifier fields: any *_id or *_number token, plus a bare 'sku'.
_ID_RE = re.compile(r"\b([a-z][a-z0-9]*(?:_[a-z0-9]+)*_(?:id|number)|sku)\b")


def load_rid_map() -> dict[str, str]:
    with open(_SPEC_PATH, encoding="utf-8") as fh:
        spec = fh.read()
    return {text.strip(): rid for rid, text in re.findall(r"\*\*([A-Z]{2}-R\d)\*\*\s+(.*)", spec)}


def agent_code(contract: AgentContract, rid_map: dict[str, str]) -> str:
    """Two-letter code shared by the agent's R-IDs, e.g. 'BM'."""
    return rid_map[contract.user_stories[0].responsibility].split("-")[0]


def entity_ids(contract: AgentContract) -> list[str]:
    """Identifier fields appearing in the agent's output_schema and test_assertion text."""
    found: set[str] = set()
    for story in contract.user_stories:
        for text in (story.output_schema, story.test_assertion):
            found.update(_ID_RE.findall(text))
    return sorted(found)


def render_hitl(story: UserStory) -> str:
    gate = story.hitl_gate
    if gate is None:
        return "None"
    parts = [f"reason: {gate.reason}", f'condition: "{gate.condition}"']
    if gate.threshold is not None:
        unit = f" {gate.threshold_unit}" if gate.threshold_unit else ""
        parts.append(f"threshold: {gate.threshold}{unit}")
    return "; ".join(parts)


def render_agent(contract: AgentContract, rid_map: dict[str, str]) -> str:
    code = agent_code(contract, rid_map)
    lines: list[str] = []
    lines.append(f"# {contract.display_name}")
    lines.append("")
    lines.append(f"**Mission:** {contract.mission}")
    lines.append("")

    lines.append("## Responsibilities")
    lines.append("")
    for responsibility in contract.responsibilities:
        rid = rid_map[responsibility]
        lines.append(f"- **{rid}** {responsibility}")
    lines.append("")

    lines.append("## User stories")
    lines.append("")
    for story in contract.user_stories:
        lines.append(f"### {story.story_id}")
        lines.append("")
        lines.append(f"- **Story:** {story.story}")
        lines.append(f"- **Tools:** {', '.join(story.tools)}")
        lines.append(f"- **Retrieval source:** {story.retrieval_source}")
        lines.append(f"- **Prompt strategy:** {story.prompt_strategy}")
        lines.append(f"- **Output schema:** {story.output_schema}")
        lines.append(f"- **HITL gate:** {render_hitl(story)}")
        lines.append(f"- **Test assertion:** {story.test_assertion}")
        lines.append("")

    lines.append("## Entity IDs required")
    lines.append("")
    ids = entity_ids(contract)
    if ids:
        lines.append(
            "Generate corpus records that define values for the following identifier "
            "fields, and reuse the same values in any evaluation rows so every reference "
            "resolves:"
        )
        lines.append("")
        for ident in ids:
            lines.append(f"- {ident}")
    else:
        lines.append("No concrete entity identifiers are referenced by this agent's fields.")
    lines.append("")

    lines.append("## Corpus doc_id prefix")
    lines.append("")
    lines.append(
        f"Prefix every corpus record's doc_id with `{code}-CORP-`, numbered sequentially "
        f"(for example `{code}-CORP-001`)."
    )
    lines.append("")
    return "\n".join(lines)


def render_router(rid_map: dict[str, str]) -> str:
    lines: list[str] = []
    lines.append("# Router")
    lines.append("")
    lines.append(
        "Five specialist agents receive routed queries. Their names, missions, and the "
        "line that distinguishes each from the others:"
    )
    lines.append("")
    for name in AGENT_ORDER:
        contract = AGENT_REGISTRY[name]
        lines.append(f"## {contract.display_name}")
        lines.append("")
        lines.append(f"- **Mission:** {contract.mission}")
        lines.append(f"- **Distinguishes:** {DISTINGUISHERS[name]}")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    os.makedirs(_OUT_DIR, exist_ok=True)
    rid_map = load_rid_map()

    written: list[str] = []
    for name in AGENT_ORDER:
        contract = AGENT_REGISTRY[name]
        path = os.path.join(_OUT_DIR, f"{name}.md")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(render_agent(contract, rid_map))
        written.append(path)

    router_path = os.path.join(_OUT_DIR, "router.md")
    with open(router_path, "w", encoding="utf-8") as fh:
        fh.write(render_router(rid_map))
    written.append(router_path)

    for path in written:
        print(f"Wrote {path}")


if __name__ == "__main__":
    main()
