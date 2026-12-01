"""
Router AI Agent specification.

MSDS 442 Final Project, Phase 1 (Requirements Analysis).

The router is the single point of failure in this architecture. Every user query passes
through it, and a misroute produces a confidently wrong answer from the wrong specialist.
It therefore gets its own labeled training set (`data/router/routing_train.json`) and its
own eval set, separate from the five agents.

Phase 1: signature and routing policy only. No implementation.
"""

from __future__ import annotations

from state_schema import VeloraAgentState, RouteDecision

# Confidence below this triggers a clarification turn rather than a dispatch.
CLARIFY_THRESHOLD: float = 0.55

# Multi-intent queries whose secondary route crosses a HITL-gated agent escalate rather
# than fan out silently. Example: "my bike arrived damaged and I want my money back"
# routes to order_shipping primary, membership_fraud secondary, and the refund leg gates.
MULTI_INTENT_ESCALATION: bool = True

ROUTING_POLICY = """
1. Classify the query into one primary intent and zero or more secondary intents.
2. If confidence < CLARIFY_THRESHOLD, route to "clarify" and ask one disambiguating
   question. Do not guess.
3. If a secondary intent exists and any intent maps to a HITL-gated action, set
   hitl.required and route to "human_review".
4. Never route medical-adjacent fitness queries (injury, cardiac, pregnancy) to
   data_science. Route to "human_review" with reason "medical_adjacent_query".
5. Employee-role queries and member-role queries may share an agent but not a tool set.
   Pass user_role through; the specialist agent enforces tool authorization.
"""


def route(state: VeloraAgentState) -> RouteDecision:
    """Classify the query and select a downstream node.

    Superseded in Phase 2. The implementation lives in `router.classify`; this function
    delegates so that any Phase 1 caller holding a reference to `router_stub.route`
    keeps working against the real router.

    New code should import `classify` from `router` directly.

    The import is deferred to call time on purpose: `router` imports ROUTING_POLICY and
    CLARIFY_THRESHOLD from this module, so a module-level import here would be circular.

    Args:
        state: graph state with `query_text`, `user_role`, and `attachments` populated.

    Returns:
        A RouteDecision. `secondary` is non-empty only for genuine multi-intent queries.
    """
    from router import classify

    return classify(state)
