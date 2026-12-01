"""
Agent contracts for the Velora multi-agent system.

MSDS 442 Final Project, Phase 1 (Requirements Analysis).

Each specialist agent is declared as data, not code. The Requirement 3 design tables in
Analysis.pdf are generated from these contracts, which guarantees the document and the
implementation cannot drift apart.

Phase 1: contracts declared, agent bodies unimplemented.
Phase 2: each contract becomes a LangGraph node specification.
Phase 3: node bodies implemented; `tools` become real callables.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

from state_schema import AgentName, HITLReason, Modality

PromptStrategy = Literal[
    "RAG-QA",
    "ReAct",
    "CoT",
    "structured-output",
    "ReAct + structured-output",
]

Tier = Literal[1, 2, 3]


@dataclass(frozen=True)
class ToolSpec:
    """A tool or API the agent may call. Phase 3 binds `name` to a callable."""

    name: str
    description: str
    arguments: dict[str, str]  # arg name -> type description
    returns: str
    mutates_state: bool = False  # True means it changes something in the world


@dataclass(frozen=True)
class HITLRule:
    """A cost-asymmetry gate. Fires regardless of model confidence."""

    reason: HITLReason
    condition: str  # human-readable predicate, formalized in Phase 2
    threshold: Optional[float] = None
    threshold_unit: Optional[str] = None


@dataclass(frozen=True)
class UserStory:
    """One Requirement 2 user story plus its Requirement 3 design row."""

    story_id: str  # e.g. "OS-1"
    responsibility: str  # verbatim line from the requirements specification
    story: str  # "As a ... I want ... so that ..."
    input_modality: list[Modality]
    routing_intent: str  # the intent label the Router must emit
    tools: list[str]  # ToolSpec.name references
    retrieval_source: str  # path to the corpus file
    prompt_strategy: PromptStrategy
    state_reads: list[str]  # keys from VeloraAgentState
    state_writes: list[str]
    output_schema: str  # description of structured_payload shape
    hitl_gate: Optional[HITLRule]
    test_assertion: str  # pass/fail criterion for the eval suite
    tier: Tier


@dataclass(frozen=True)
class AgentContract:
    """Full specification for one specialist agent."""

    name: AgentName
    display_name: str
    route_label: str  # "A" - "E" per the logical architecture diagram
    mission: str
    responsibilities: list[str]  # verbatim from the spec
    tools: list[ToolSpec]
    corpus_path: str
    eval_path: str
    supports_multimodal: bool
    multimodal_justification: str
    hitl_rules: list[HITLRule] = field(default_factory=list)
    user_stories: list[UserStory] = field(default_factory=list)


# --------------------------------------------------------------------------------------
# Registry
# --------------------------------------------------------------------------------------
# Populated in Requirement 2 / 3 work. Declared here so downstream modules
# (generate_synthetic_data.py, validate_data.py, the table renderer) can import a stable
# symbol.

AGENT_REGISTRY: dict[AgentName, AgentContract] = {}


def register(contract: AgentContract) -> AgentContract:
    """Add a contract to the registry. Raises on duplicate registration."""
    if contract.name in AGENT_REGISTRY:
        raise ValueError(f"Agent already registered: {contract.name}")
    AGENT_REGISTRY[contract.name] = contract
    return contract


def all_user_stories() -> list[UserStory]:
    """Flatten every story across every agent. Expected length after Requirement 2: 15."""
    return [s for c in AGENT_REGISTRY.values() for s in c.user_stories]
