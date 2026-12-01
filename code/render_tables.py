"""
Render Requirement 3 design tables from the agent contracts.

MSDS 442 Final Project, Phase 1 (Requirements Analysis).

Emits docs/analysis/03_design_tables.md from agent_contracts.AGENT_REGISTRY. No table
content is hand-typed: every row is read from a UserStory, so the design specification
and the Phase 2/3 implementation share a single source and cannot drift.

Run from the repository root:
    python code/render_tables.py
"""

from __future__ import annotations

import os
import re
import sys

# Allow running from the repo root without installing the package.
_CODE_DIR = os.path.dirname(os.path.abspath(__file__))
if _CODE_DIR not in sys.path:
    sys.path.insert(0, _CODE_DIR)

import agents  # noqa: F401  (import triggers registration of all five contracts)
from agent_contracts import AGENT_REGISTRY, UserStory

_REPO_ROOT = os.path.dirname(_CODE_DIR)
_SPEC_PATH = os.path.join(_REPO_ROOT, "docs", "requirements", "requirements_spec_extract.md")
_OUT_PATH = os.path.join(_REPO_ROOT, "docs", "analysis", "03_design_tables.md")

# Fixed column set from CLAUDE.md. Do not add, drop, or reorder.
COLUMNS = [
    "Story ID",
    "Responsibility mapped",
    "Input modality",
    "Trigger/routing intent",
    "Tools & APIs called",
    "Retrieval source",
    "Prompt strategy",
    "State keys read/written",
    "Output schema",
    "HITL gate (Y/N + threshold)",
    "Test assertion",
]

# Render order follows the logical architecture (route labels A through E).
AGENT_ORDER = [
    "business_marketing",
    "data_science",
    "membership_fraud",
    "order_shipping",
    "product_recommendation",
]


def load_rid_map() -> dict[str, str]:
    """Map each verbatim responsibility line to its R-ID from the spec extract."""
    with open(_SPEC_PATH, encoding="utf-8") as fh:
        spec = fh.read()
    return {text.strip(): rid for rid, text in re.findall(r"\*\*([A-Z]{2}-R\d)\*\*\s+(.*)", spec)}


def cell(value: str) -> str:
    """Escape a value for a Markdown table cell."""
    return value.replace("|", "\\|").strip()


def hitl_cell(story: UserStory) -> str:
    """Render the HITL gate column as Y/N plus reason and threshold."""
    gate = story.hitl_gate
    if gate is None:
        return "N"
    if gate.threshold is not None:
        unit = f" {gate.threshold_unit}" if gate.threshold_unit else ""
        return f"Y ({gate.reason}, threshold {gate.threshold}{unit})"
    return f"Y ({gate.reason})"


def state_cell(story: UserStory) -> str:
    reads = ", ".join(story.state_reads)
    writes = ", ".join(story.state_writes)
    return f"reads: {reads}; writes: {writes}"


def row(story: UserStory, rid_map: dict[str, str]) -> str:
    rid = rid_map[story.responsibility]
    values = [
        story.story_id,
        f"{rid}: {story.responsibility}",
        ", ".join(story.input_modality),
        story.routing_intent,
        ", ".join(story.tools),
        story.retrieval_source,
        story.prompt_strategy,
        state_cell(story),
        story.output_schema,
        hitl_cell(story),
        story.test_assertion,
    ]
    return "| " + " | ".join(cell(str(v)) for v in values) + " |"


def render() -> str:
    rid_map = load_rid_map()
    lines: list[str] = []
    lines.append("# Requirement 3: Design and Implementation Tables")
    lines.append("")
    lines.append(
        "The five tables below are generated directly from the agent contracts in "
        "code/agents/ by code/render_tables.py, not authored separately. Each row is one "
        "Requirement 2 user story expanded into its Requirement 3 design fields, so the "
        "design specification and the Phase 3 implementation are read from a single source "
        "and cannot drift. The column set is fixed: Story ID, Responsibility mapped, Input "
        "modality, Trigger and routing intent, Tools and APIs called, Retrieval source, "
        "Prompt strategy, State keys read and written, Output schema, HITL gate, and Test "
        "assertion. State key names are the fields of VeloraAgentState in "
        "code/state_schema.py."
    )
    lines.append("")

    header = "| " + " | ".join(COLUMNS) + " |"
    sep = "|" + "|".join(["---"] * len(COLUMNS)) + "|"

    for name in AGENT_ORDER:
        contract = AGENT_REGISTRY[name]
        lines.append(f"## Route {contract.route_label}: {contract.display_name}")
        lines.append("")
        lines.append(f"**Mission.** {contract.mission}")
        lines.append("")
        lines.append(header)
        lines.append(sep)
        for story in contract.user_stories:
            lines.append(row(story, rid_map))
        lines.append("")

    lines.append("## From tables to evaluation")
    lines.append("")
    lines.append(
        "The Test assertion column is the contract for Phase 3: each entry becomes one row "
        "of the evaluation suite, and an agent implementation passes only when every "
        "assertion for its stories holds against the state fields named above. Requirement 4 "
        "populates the retrieval sources and the labeled evaluation data that these "
        "assertions run against."
    )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    content = render()
    with open(_OUT_PATH, "w", encoding="utf-8") as fh:
        fh.write(content)
    print(f"Wrote {_OUT_PATH}")


if __name__ == "__main__":
    main()
