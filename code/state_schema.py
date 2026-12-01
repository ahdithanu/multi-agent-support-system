"""
Graph state schema for the Velora multi-agent system.

MSDS 442 Final Project, Phase 1 (Requirements Analysis).

This module is intentionally declarative. It defines the state contract that the
LangGraph supervisor and all five specialist agents read from and write to. No agent
logic lives here.

Phase 1 deliverable status: schema is final. Phase 2 wires nodes against it. Phase 3
implements the node bodies. Changing a key here after Phase 1 means touching every agent.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Optional
from typing_extensions import TypedDict

# LangGraph import is deferred so this file is inspectable without the dependency
# installed. Phase 2 replaces the fallback with the real reducer.
try:
    from langgraph.graph.message import add_messages
except ImportError:  # pragma: no cover - Phase 1 stub path

    def add_messages(left: list, right: list) -> list:  # type: ignore[misc]
        """Fallback reducer. Replaced by langgraph.graph.message.add_messages in Phase 2."""
        return (left or []) + (right or [])


# --------------------------------------------------------------------------------------
# Enumerations
# --------------------------------------------------------------------------------------

AgentName = Literal[
    "business_marketing",
    "data_science",
    "membership_fraud",
    "order_shipping",
    "product_recommendation",
]

RouteTarget = Literal[
    "business_marketing",
    "data_science",
    "membership_fraud",
    "order_shipping",
    "product_recommendation",
    "human_review",
    "clarify",
    "end",
]

UserRole = Literal[
    "member",
    "marketing_specialist",
    "data_analyst",
    "support_agent",
    "fulfillment_coordinator",
    "trust_safety_analyst",
]

Modality = Literal["text", "image", "video", "structured"]

HITLReason = Literal[
    "refund_over_threshold",
    "warranty_exception",
    "account_lockdown",
    "inventory_commitment",
    "customer_facing_publish",
    "medical_adjacent_query",
    "dispute_adjudication",
    "account_termination",
    # Emitted by router.policy_prefilter when a competitor term is present. Was
    # missing here, so human_review_node could not record it and fell through to
    # the medical default, mislabelling every competitor refusal.
    "competitor_analysis_declined",
    "low_route_confidence",
    "multi_intent_conflict",
]

HITLDecision = Literal["approved", "rejected", "modified", "pending"]


# --------------------------------------------------------------------------------------
# Sub-structures
# --------------------------------------------------------------------------------------


class Attachment(TypedDict):
    """A non-text input. Only the four multimodal paths identified in Requirement 1
    should ever populate this: damaged-shipment photo, equipment setup photo,
    form-check video, error-screen screenshot."""

    attachment_id: str
    modality: Modality
    uri: str
    mime_type: str
    caption: Optional[str]


class RetrievedDoc(TypedDict):
    """One chunk returned by an agent's retriever."""

    doc_id: str
    source: str  # corpus filename, e.g. "data/order_shipping/corpus.json"
    content: str
    score: float


class ToolInvocation(TypedDict):
    """A single tool/API call made by a specialist agent."""

    tool_name: str
    arguments: dict[str, Any]
    result: Optional[dict[str, Any]]
    error: Optional[str]
    latency_ms: Optional[int]


class RouteDecision(TypedDict):
    """Output of the Router AI Agent. Persisted for router evaluation in Phase 3."""

    primary: RouteTarget
    confidence: float  # 0.0 - 1.0
    secondary: list[RouteTarget]  # non-empty on multi-intent queries
    rationale: str


class HITLRequest(TypedDict):
    """Raised by any node whose action crosses a cost-asymmetry gate.

    Gating is on cost asymmetry, not model confidence. A confident wrong refund is
    still a wrong refund.
    """

    required: bool
    reason: Optional[HITLReason]
    proposed_action: Optional[dict[str, Any]]
    threshold_value: Optional[float]  # e.g. dollar amount that triggered the gate
    decision: HITLDecision
    reviewer_id: Optional[str]
    reviewer_note: Optional[str]


class AgentResponse(TypedDict):
    """Structured output every specialist agent must return. Free-text-only responses
    are not permitted; the eval suite asserts against these fields."""

    agent: AgentName
    story_id: Optional[str]  # e.g. "OS-1", links a response back to its user story
    answer_text: str
    structured_payload: dict[str, Any]
    citations: list[str]  # doc_ids from retrieved_docs
    confidence: float
    escalated: bool


# --------------------------------------------------------------------------------------
# Graph state
# --------------------------------------------------------------------------------------


class VeloraAgentState(TypedDict, total=False):
    """Shared state passed between every node in the LangGraph.

    Keys are grouped by writer. The "State keys read/written" column in the
    Requirement 3 design tables refers to the names in this class.
    """

    # --- Written by the entry node -----------------------------------------------
    trace_id: str
    session_id: str
    user_id: str
    user_role: UserRole
    query_text: str
    attachments: list[Attachment]
    messages: Annotated[list, add_messages]

    # --- Written by the Router AI Agent ------------------------------------------
    route: RouteDecision
    turn_count: int

    # --- Written by specialist agents --------------------------------------------
    active_agent: Optional[AgentName]
    retrieved_docs: list[RetrievedDoc]
    tool_calls: list[ToolInvocation]
    agent_response: Optional[AgentResponse]

    # --- Written by the human-in-the-loop node -----------------------------------
    hitl: HITLRequest

    # --- Written by any node ------------------------------------------------------
    errors: list[str]
    audit_log: list[dict[str, Any]]


def initial_state(
    *,
    trace_id: str,
    session_id: str,
    user_id: str,
    user_role: UserRole,
    query_text: str,
    attachments: Optional[list[Attachment]] = None,
) -> VeloraAgentState:
    """Construct a fresh state object. Phase 2 calls this at graph entry."""
    return VeloraAgentState(
        trace_id=trace_id,
        session_id=session_id,
        user_id=user_id,
        user_role=user_role,
        query_text=query_text,
        attachments=attachments or [],
        messages=[],
        turn_count=0,
        active_agent=None,
        retrieved_docs=[],
        tool_calls=[],
        agent_response=None,
        hitl=HITLRequest(
            required=False,
            reason=None,
            proposed_action=None,
            threshold_value=None,
            decision="pending",
            reviewer_id=None,
            reviewer_note=None,
        ),
        errors=[],
        audit_log=[],
    )
