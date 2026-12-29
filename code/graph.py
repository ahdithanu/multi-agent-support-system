"""
Requirement 2: LangGraph logical architecture for the Velora multi-agent system.

Topology
--------
    entry -> router -> {five specialist agents | human_review | clarify} -> END

The router is the only node with conditional out-edges. Every specialist agent
edges to human_review when it raises a HITL gate, otherwise straight to END.

Design notes
------------
* build_graph() constructs and compiles fresh every call. Node functions are
  captured at call time, so a stale compiled object will silently keep running
  old code. Never reuse a module-level compiled graph across edits.
* Every key written by any node MUST exist in VeloraAgentState. LangGraph drops
  undeclared channels without raising. assert_channels_declared() guards this.
* Phase 2 scope: order_shipping, membership_fraud, and business_marketing carry
  working implementations. data_science and product_recommendation are declared
  nodes returning a structured not-implemented response.
"""

from __future__ import annotations

import sys
import pathlib
from typing import Any, Callable, Optional

_CODE_DIR = pathlib.Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt

import re
import typing

from state_schema import (
    VeloraAgentState,
    AgentResponse,
    HITLRequest,
    HITLReason,
    RouteDecision,
)

# "[policy:medical_adjacent_query] ..." -> medical_adjacent_query
_POLICY_TAG = re.compile(r"^\[policy:([a-z_]+)\]")
# Validated against the schema so an unknown tag can never reach HITLRequest.
_HITL_REASONS = frozenset(typing.get_args(HITLReason))

# Agents that have working story implementations this phase.
IMPLEMENTED_AGENTS = ("order_shipping", "membership_fraud", "business_marketing")

# Every specialist node in the logical architecture diagram.
SPECIALIST_AGENTS = (
    "business_marketing",
    "data_science",
    "membership_fraud",
    "order_shipping",
    "product_recommendation",
)

CLARIFY_THRESHOLD = 0.55


# ----------------------------------------------------------------------------------
# Guards against LangGraph silent failures
# ----------------------------------------------------------------------------------

def assert_channels_declared(*keys: str) -> None:
    """Fail loudly if a node writes a key the state schema does not declare.

    LangGraph drops undeclared channels silently. This turns that into an error.
    """
    declared = set(VeloraAgentState.__annotations__)
    undeclared = [k for k in keys if k not in declared]
    if undeclared:
        raise KeyError(
            f"Node would write undeclared state channel(s): {undeclared}. "
            f"Add them to VeloraAgentState or the write is silently dropped."
        )


def _audit(state: VeloraAgentState, node: str, detail: dict[str, Any]) -> list[dict]:
    """Append-only audit trail. Returned, never mutated in place."""
    entry = {"node": node, "trace_id": state.get("trace_id"), **detail}
    return list(state.get("audit_log", [])) + [entry]


def not_implemented_response(agent: str) -> AgentResponse:
    """Structured response for agents deferred out of the Phase 2 prototype."""
    return AgentResponse(
        agent=agent,
        story_id=None,
        answer_text=(
            f"The {agent} agent is declared in the architecture with a full contract "
            f"and tool specification, but its user-story implementation is deferred "
            f"beyond the Phase 2 prototype scope."
        ),
        structured_payload={"status": "not_implemented_this_phase", "agent": agent},
        citations=[],
        confidence=0.0,
        escalated=False,
    )


# ----------------------------------------------------------------------------------
# Nodes
# ----------------------------------------------------------------------------------

def entry_node(state: VeloraAgentState) -> dict:
    """Normalizes the incoming turn. Writes nothing the caller did not supply."""
    assert_channels_declared("turn_count", "audit_log")
    return {
        "turn_count": state.get("turn_count", 0) + 1,
        "audit_log": _audit(state, "entry", {"query": state.get("query_text", "")[:80]}),
    }


def make_router_node(classify: Callable[[VeloraAgentState], RouteDecision]):
    """Router node factory. `classify` is injected so the graph topology can be
    built and rendered before the LLM-backed classifier exists."""

    def router_node(state: VeloraAgentState) -> dict:
        assert_channels_declared("route", "audit_log")
        decision = classify(state)
        return {
            "route": decision,
            "audit_log": _audit(state, "router", {
                "primary": decision["primary"],
                "confidence": decision["confidence"],
                "secondary": decision.get("secondary", []),
            }),
        }

    return router_node


def make_agent_node(agent: str, handler: Optional[Callable] = None):
    """Specialist agent node factory.

    `handler(state) -> (AgentResponse, HITLRequest | None, list[RetrievedDoc],
    list[ToolInvocation])`. When no handler is supplied the node returns the
    structured not-implemented response, which is how data_science and
    product_recommendation stay in the graph without faking capability.
    """

    def agent_node(state: VeloraAgentState) -> dict:
        assert_channels_declared(
            "active_agent", "agent_response", "hitl",
            "retrieved_docs", "tool_calls", "audit_log",
        )

        if handler is None:
            response = not_implemented_response(agent)
            return {
                "active_agent": agent,
                "agent_response": response,
                "audit_log": _audit(state, agent, {"status": "not_implemented"}),
            }

        response, hitl, docs, tools = handler(state)
        out: dict[str, Any] = {
            "active_agent": agent,
            "agent_response": response,
            "retrieved_docs": docs,
            "tool_calls": tools,
            "audit_log": _audit(state, agent, {
                "story_id": response.get("story_id"),
                "escalated": response.get("escalated"),
                "n_docs": len(docs),
                "tools": [t["tool_name"] for t in tools],
            }),
        }
        if hitl is not None:
            out["hitl"] = hitl
        return out

    return agent_node


def human_review_node(state: VeloraAgentState) -> dict:
    """Terminal hold for anything that crossed a cost-asymmetry gate.

    The agent has already produced a *proposed* action. This node does not
    execute it. When the graph is built with a checkpointer, await_review follows
    and pauses the run for a real reviewer.
    """
    assert_channels_declared("hitl", "audit_log")

    hitl = dict(state.get("hitl") or {})
    route = state.get("route") or {}

    if not hitl.get("reason"):
        # Router-originated escalation (policy pre-filter, low confidence, multi-intent).
        primary = route.get("primary")
        conf = route.get("confidence", 1.0)

        # The pre-filter already names its reason in the rationale as
        # "[policy:<reason>]". Read it rather than inferring, which previously
        # defaulted every non-confidence escalation to medical_adjacent_query and
        # mislabelled competitor refusals in the audit trail.
        policy_reason = None
        m = _POLICY_TAG.match(route.get("rationale", "") or "")
        if m and m.group(1) in _HITL_REASONS:
            policy_reason = m.group(1)

        if policy_reason:
            hitl["reason"] = policy_reason
        elif conf < CLARIFY_THRESHOLD:
            hitl["reason"] = "low_route_confidence"
        elif route.get("secondary"):
            hitl["reason"] = "multi_intent_conflict"
        else:
            hitl["reason"] = "low_route_confidence"
        hitl["proposed_action"] = {"router_primary": primary}

    hitl["required"] = True
    hitl.setdefault("decision", "pending")
    hitl.setdefault("reviewer_id", None)
    hitl.setdefault("reviewer_note", None)
    hitl.setdefault("threshold_value", None)

    return {
        "hitl": HITLRequest(**hitl),
        "audit_log": _audit(state, "human_review", {
            "reason": hitl.get("reason"), "decision": hitl["decision"],
        }),
    }


def await_review_node(state: VeloraAgentState) -> dict:
    """Pauses the run until a reviewer answers, then records what they decided.

    Separate from human_review because interrupt() discards the writes of the node
    it is called in: the pending gate has to be committed to state before the
    pause, or a caller would see a held request with no reason on it.

    LangGraph re-runs this node from the top on resume, so nothing with a side
    effect may go above interrupt(). Approval is recorded, not acted on: this
    project has no order, payment or publishing backend to execute against.
    """
    assert_channels_declared("hitl", "audit_log")
    hitl = dict(state.get("hitl") or {})
    review = interrupt({
        "trace_id": state.get("trace_id"),
        "reason": hitl.get("reason"),
        "proposed_action": hitl.get("proposed_action"),
    })

    decision = review.get("decision")
    if decision not in ("approved", "rejected", "modified"):
        raise ValueError(f"Not a final review decision: {decision!r}")
    hitl["decision"] = decision
    hitl["reviewer_id"] = review["reviewer_id"]
    hitl["reviewer_note"] = review.get("note")
    return {
        "hitl": HITLRequest(**hitl),
        "audit_log": _audit(state, "await_review", {
            "decision": decision, "reviewer_id": review["reviewer_id"],
        }),
    }


def clarify_node(state: VeloraAgentState) -> dict:
    """Asks exactly one disambiguating question. Never guesses an agent."""
    assert_channels_declared("agent_response", "audit_log")
    route = state.get("route") or {}
    response = AgentResponse(
        agent="order_shipping",  # placeholder; clarify produces no agent work
        story_id=None,
        answer_text=(
            "I want to route this correctly. Could you tell me whether this is about "
            "an existing order, your account or billing, or a product question?"
        ),
        structured_payload={
            "clarify": True,
            "router_confidence": route.get("confidence"),
            "reason": "low_confidence",
        },
        citations=[],
        confidence=route.get("confidence", 0.0),
        escalated=False,
    )
    return {
        "agent_response": response,
        "audit_log": _audit(state, "clarify", {"confidence": route.get("confidence")}),
    }


# ----------------------------------------------------------------------------------
# Edge logic
# ----------------------------------------------------------------------------------

def route_from_router(state: VeloraAgentState) -> str:
    """Conditional edge out of the router. Returns a node name."""
    route = state.get("route") or {}
    primary = route.get("primary", "clarify")
    confidence = route.get("confidence", 0.0)

    if primary in ("human_review", "clarify"):
        return primary
    if confidence < CLARIFY_THRESHOLD:
        return "clarify"
    if primary in SPECIALIST_AGENTS:
        return primary
    return "clarify"


def route_from_agent(state: VeloraAgentState) -> str:
    """Specialist agents escalate to human_review when a gate fired."""
    hitl = state.get("hitl") or {}
    response = state.get("agent_response") or {}
    if hitl.get("required") or response.get("escalated"):
        return "human_review"
    return END


# ----------------------------------------------------------------------------------
# Graph construction
# ----------------------------------------------------------------------------------

def build_graph(classify, handlers: Optional[dict[str, Callable]] = None,
                checkpointer=None):
    """Build and compile the graph fresh.

    Args:
        classify: callable(state) -> RouteDecision. The router brain.
        handlers: optional {agent_name: handler}. Agents absent from this dict
            become declared-but-not-implemented nodes.
        checkpointer: optional LangGraph checkpointer. With one, a gated run pauses
            at await_review and is resumed with Command(resume=...). Without one a
            pause could never be resumed, so gated runs end at human_review.

    Returns:
        A compiled LangGraph. Call this again after any edit; do not cache.
    """
    handlers = handlers or {}
    builder = StateGraph(VeloraAgentState)

    builder.add_node("entry", entry_node)
    builder.add_node("router", make_router_node(classify))
    for agent in SPECIALIST_AGENTS:
        builder.add_node(agent, make_agent_node(agent, handlers.get(agent)))
    builder.add_node("human_review", human_review_node)
    builder.add_node("clarify", clarify_node)

    builder.add_edge(START, "entry")
    builder.add_edge("entry", "router")

    builder.add_conditional_edges(
        "router",
        route_from_router,
        {**{a: a for a in SPECIALIST_AGENTS},
         "human_review": "human_review",
         "clarify": "clarify"},
    )

    for agent in SPECIALIST_AGENTS:
        builder.add_conditional_edges(
            agent, route_from_agent, {"human_review": "human_review", END: END}
        )

    if checkpointer is None:
        builder.add_edge("human_review", END)
    else:
        builder.add_node("await_review", await_review_node)
        builder.add_edge("human_review", "await_review")
        builder.add_edge("await_review", END)
    builder.add_edge("clarify", END)

    return builder.compile(checkpointer=checkpointer)


def render_mermaid(compiled) -> str:
    """Requirement 2: print the Mermaid diagram of the graph."""
    return compiled.get_graph().draw_mermaid()