"""
Phase 2 working handlers for OS-1, MF-1, and BM-1.

Each handler satisfies the contract consumed by graph.make_agent_node:

    handler(state) -> (AgentResponse, HITLRequest | None,
                       list[RetrievedDoc], list[ToolInvocation])

Resolution is deterministic. No LLM call is made anywhere in this module. A story's
record is found in two steps:

1. Literal entity-id match. Every entity value in the candidate pool is checked for a
   word-boundary occurrence in state["query_text"]. This is how OS-1 resolves, because
   its queries name the order id outright.
2. Lexical retrieval over the corpus `content` field, IDF-weighted and length
   normalized. This is how MF-1 and BM-1 resolve, because their queries describe the
   account or name the campaign without ever citing the id.

The candidate pool for a story is the set of corpus records whose `record` object has
exactly the key shape that story's output_schema declares. The three corpora are cleanly
partitioned this way (one shape per story), so the filter is exact rather than heuristic.

Tool execution policy: a handler executes only tools the contract declares
non-mutating. Mutating tools such as account_action are described in the proposed
action and never invoked. The MF-1 test assertion depends on this.

HITL thresholds are read from the story's HITLRule in the agent contract, never
hardcoded here. Changing the gate is a contract edit, not a handler edit.
"""

from __future__ import annotations

import json
import math
import pathlib
import re
import sys
import time
from collections import Counter
from typing import Any, Optional

_CODE_DIR = pathlib.Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

_ROOT = _CODE_DIR.parent

from agent_contracts import AGENT_REGISTRY, AgentContract, ToolSpec, UserStory
from state_schema import (
    AgentResponse,
    HITLRequest,
    VeloraAgentState,
    RetrievedDoc,
    ToolInvocation,
)

# Importing the five contract modules populates AGENT_REGISTRY.
import agents  # noqa: F401


# ----------------------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------------------

# Record key shape that identifies a story's candidate records inside its corpus.
STORY_RECORD_SHAPE: dict[str, frozenset[str]] = {
    "OS-1": frozenset({"order"}),
    "OS-2": frozenset({"claim", "proposed_resolution", "requires_approval"}),
    "OS-3": frozenset({"inventory", "proposed_action", "requires_approval"}),
    "MF-1": frozenset({"risk", "proposed_action", "requires_approval"}),
    "MF-2": frozenset({"diagnosis", "steps", "reset_initiated"}),
    "MF-3": frozenset({"dispute_ticket", "adjudication"}),
    "BM-1": frozenset({"campaigns", "as_of_date"}),
    "BM-2": frozenset({"draft", "requires_publish_approval"}),
    "BM-3": frozenset({"brand_metrics", "competitor_analysis", "refusal_reason"}),
    "DS-1": frozenset({"insight", "supporting_series"}),
    "DS-2": frozenset({"answer"}),
    "DS-3": frozenset({"form_assessment", "medical_language_detected", "escalated"}),
    "PR-1": frozenset({"recommendations", "based_on"}),
    "PR-2": frozenset({"compatibility", "detected_equipment", "specs"}),
    "PR-3": frozenset({"bundle", "requires_publish_approval"}),
}

# Below this normalized retrieval score no record is considered a match. Set well under
# the lowest score observed on the shipped eval rows (1.32) so it catches off-topic
# queries without ever firing on a legitimate one.
MIN_RETRIEVAL_SCORE = 0.35

# Number of retrieved documents surfaced in state. The resolved record is always first.
TOP_K = 3

_STOPWORDS = frozenset(
    """a an and are as at be but by can could did do does for from get give had has have
    how i if in into is it its me my not of on or our so tell that the their them then
    there these this to up us was we what when where which who why will with you your""".split()
)


# ----------------------------------------------------------------------------------
# Corpus access
# ----------------------------------------------------------------------------------

_CORPUS_CACHE: dict[str, list[dict[str, Any]]] = {}


def load_corpus(agent: str) -> list[dict[str, Any]]:
    """Load and cache an agent's corpus. Path comes from the contract, not a literal."""
    if agent not in _CORPUS_CACHE:
        path = _ROOT / AGENT_REGISTRY[agent].corpus_path
        with path.open(encoding="utf-8") as fh:
            _CORPUS_CACHE[agent] = json.load(fh)
    return _CORPUS_CACHE[agent]


def candidates(agent: str, story_id: str) -> list[dict[str, Any]]:
    """Corpus records whose record shape matches the story's declared output schema."""
    shape = STORY_RECORD_SHAPE[story_id]
    pool = [r for r in load_corpus(agent) if frozenset(r["record"]) == shape]
    if not pool:
        raise LookupError(
            f"No {agent} corpus record matches the {story_id} record shape "
            f"{sorted(shape)}. The corpus and the story contract have drifted."
        )
    return pool


def story_of(agent: str, story_id: str) -> UserStory:
    contract: AgentContract = AGENT_REGISTRY[agent]
    for s in contract.user_stories:
        if s.story_id == story_id:
            return s
    raise KeyError(f"{agent} declares no story {story_id}")


def _toolspec(agent: str, name: str) -> ToolSpec:
    for t in AGENT_REGISTRY[agent].tools:
        if t.name == name:
            return t
    raise KeyError(f"{agent} declares no tool {name}")


def read_only_tool(agent: str, story_id: str) -> ToolSpec:
    """The one non-mutating tool a story executes. Mutating tools are proposed only."""
    for name in story_of(agent, story_id).tools:
        spec = _toolspec(agent, name)
        if not spec.mutates_state:
            return spec
    raise LookupError(f"{agent}/{story_id} declares no non-mutating tool to execute")


# ----------------------------------------------------------------------------------
# Deterministic resolution
# ----------------------------------------------------------------------------------


def _tokens(text: str) -> list[str]:
    return [
        t
        for t in re.findall(r"[a-z0-9]+", text.lower())
        if len(t) > 1 and t not in _STOPWORDS
    ]


def _idf(pool: list[dict[str, Any]]) -> dict[str, float]:
    n = len(pool)
    df: Counter[str] = Counter()
    for rec in pool:
        df.update(set(_tokens(rec["content"])))
    return {term: math.log((n + 1) / (count + 1)) + 1.0 for term, count in df.items()}


def rank_by_content(pool: list[dict[str, Any]], query: str) -> list[tuple[float, dict]]:
    """IDF-weighted, length-normalized overlap between the query and each `content`.

    Deterministic and dependency free. Ties break on doc_id so repeated runs are stable.
    """
    idf = _idf(pool)
    q_terms = Counter(_tokens(query))
    scored: list[tuple[float, dict]] = []
    for rec in pool:
        c_terms = Counter(_tokens(rec["content"]))
        raw = sum(
            idf.get(term, 0.0) * min(n, c_terms[term])
            for term, n in q_terms.items()
            if term in c_terms
        )
        length = sum(c_terms.values())
        scored.append((raw / math.sqrt(length) if length else 0.0, rec))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["doc_id"]))
    return scored


def match_entity_literal(
    pool: list[dict[str, Any]], query: str
) -> Optional[tuple[dict, str, str]]:
    """Find a record whose entity value appears verbatim in the query.

    Returns (record, entity_key, entity_value), or None. Longest value wins so that
    'ITEM-CYCLEPLUS-58213' is preferred over a shorter id it contains.
    """
    hits: list[tuple[int, str, str, dict]] = []
    for rec in pool:
        for key, value in rec.get("entities", {}).items():
            if not isinstance(value, str):
                continue
            if re.search(rf"(?<![A-Za-z0-9]){re.escape(value)}(?![A-Za-z0-9])", query, re.I):
                hits.append((len(value), key, value, rec))
    if not hits:
        return None
    hits.sort(key=lambda h: (-h[0], h[3]["doc_id"]))
    _, key, value, rec = hits[0]
    return rec, key, value


class Resolution:
    """Outcome of resolving a query to exactly one corpus record."""

    def __init__(
        self,
        record: Optional[dict],
        method: str,
        confidence: float,
        docs: list[RetrievedDoc],
        entity: Optional[tuple[str, str]] = None,
    ) -> None:
        self.record = record
        self.method = method
        self.confidence = confidence
        self.docs = docs
        self.entity = entity

    @property
    def found(self) -> bool:
        return self.record is not None


def resolve(agent: str, story_id: str, query: str) -> Resolution:
    """Resolve a query to one corpus record. Entity-id match first, retrieval second."""
    pool = candidates(agent, story_id)
    ranked = rank_by_content(pool, query)
    score_of = {rec["doc_id"]: score for score, rec in ranked}

    literal = match_entity_literal(pool, query)
    if literal is not None:
        record, key, value = literal
        method, confidence, entity = "entity_id_match", 1.0, (key, value)
    else:
        top_score, record = ranked[0]
        if top_score < MIN_RETRIEVAL_SCORE:
            return Resolution(None, "unresolved", 0.0, [], None)
        runner_up = ranked[1][0] if len(ranked) > 1 else 0.0
        margin = 1.0 - (runner_up / top_score) if top_score > 0 else 0.0
        method = "lexical_retrieval"
        confidence = round(min(1.0, 0.55 + 0.45 * margin), 3)
        ents = record.get("entities", {})
        entity = next(iter(ents.items()), None) if ents else None

    ordered = [record] + [r for _, r in ranked if r["doc_id"] != record["doc_id"]]
    docs: list[RetrievedDoc] = [
        RetrievedDoc(
            doc_id=r["doc_id"],
            source=r.get("source", AGENT_REGISTRY[agent].corpus_path),
            content=r["content"],
            score=round(1.0 if (r is record and method == "entity_id_match")
                        else score_of.get(r["doc_id"], 0.0), 4),
        )
        for r in ordered[:TOP_K]
    ]
    return Resolution(record, method, confidence, docs, entity)


# ----------------------------------------------------------------------------------
# Shared plumbing
# ----------------------------------------------------------------------------------


def _invoke(agent: str, story_id: str, record: dict) -> ToolInvocation:
    """Record the deterministic lookup as a ToolInvocation.

    Arguments are the corpus record's `entities` dict, which is exactly the key the
    tool looks the record up by. `result` is the `record` object it returned.
    """
    spec = read_only_tool(agent, story_id)
    started = time.perf_counter()
    result = record["record"]
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return ToolInvocation(
        tool_name=spec.name,
        arguments=dict(record.get("entities", {})),
        result=result,
        error=None,
        latency_ms=elapsed_ms,
    )


def _not_found(agent: str, story_id: str, query: str):
    """Uniform response when no corpus record clears the resolution floor."""
    response = AgentResponse(
        agent=agent,
        story_id=story_id,
        answer_text=(
            "I could not match that request to a record in the "
            f"{AGENT_REGISTRY[agent].display_name} corpus. Please supply the "
            "identifier directly."
        ),
        structured_payload={"status": "record_not_found", "query": query},
        citations=[],
        confidence=0.0,
        escalated=False,
    )
    return response, None, [], []


# ----------------------------------------------------------------------------------
# OS-1: order status lookup. Tier 1, no gate.
# ----------------------------------------------------------------------------------


def handle_os_1(
    state: VeloraAgentState,
) -> tuple[AgentResponse, Optional[HITLRequest], list[RetrievedDoc], list[ToolInvocation]]:
    """OS-1. Return live status, carrier, and tracking for a customer order.

    Tier 1. Deterministic lookup over owned logistics data, no HITL gate. The order id
    is named in the query, so resolution is an exact entity match.
    """
    agent, story_id = "order_shipping", "OS-1"
    query = state.get("query_text", "")
    res = resolve(agent, story_id, query)
    if not res.found:
        return _not_found(agent, story_id, query)

    payload = res.record["record"]
    order = payload["order"]
    tools = [_invoke(agent, story_id, res.record)]

    parts = [
        f"Order {order['order_id']} is {order['status'].replace('_', ' ')} "
        f"via {order['carrier']}."
    ]
    if order.get("tracking_number"):
        parts.append(f"Tracking number {order['tracking_number']}.")
    if order.get("eta_date"):
        parts.append(f"Estimated delivery {order['eta_date']}.")
    if order.get("last_scan"):
        parts.append(f"Last carrier scan: {order['last_scan']}.")

    response = AgentResponse(
        agent=agent,
        story_id=story_id,
        answer_text=" ".join(parts),
        structured_payload=payload,
        citations=[res.record["doc_id"]],
        confidence=res.confidence,
        escalated=False,
    )
    return response, None, res.docs, tools


# ----------------------------------------------------------------------------------
# MF-1: fraud signal compilation. Tier 2, gates on risk_score.
# ----------------------------------------------------------------------------------


def handle_mf_1(
    state: VeloraAgentState,
) -> tuple[AgentResponse, Optional[HITLRequest], list[RetrievedDoc], list[ToolInvocation]]:
    """MF-1. Compile suspicious-activity signals and propose a lockdown for approval.

    Tier 2. Gates on account_lockdown when risk_score exceeds the contract threshold
    (0.8). The gate is cost asymmetry, not model confidence: locking a legitimate
    member out is expensive and the lookup itself is never uncertain.

    account_action is declared on the story but is mutating, so it is proposed in the
    payload and never executed here.
    """
    agent, story_id = "membership_fraud", "MF-1"
    query = state.get("query_text", "")
    res = resolve(agent, story_id, query)
    if not res.found:
        return _not_found(agent, story_id, query)

    payload = res.record["record"]
    risk = payload["risk"]
    score = float(risk["risk_score"])
    proposed = payload["proposed_action"]
    tools = [_invoke(agent, story_id, res.record)]

    gate = story_of(agent, story_id).hitl_gate
    threshold = float(gate.threshold)
    gated = score > threshold

    account_id = (res.record.get("entities") or {}).get("account_id", "the account")
    signal_types = ", ".join(s["type"] for s in risk.get("signals", []))
    parts = [
        f"Account {account_id} carries a risk score of {score} across "
        f"{len(risk.get('signals', []))} signal(s): {signal_types}."
    ]
    if gated:
        parts.append(
            f"That exceeds the {threshold} lockdown threshold, so a "
            f"{proposed['type']} scoped to {proposed['scope']} is proposed and held "
            f"for analyst approval. No account action has been executed."
        )
    else:
        parts.append(
            f"That is at or below the {threshold} lockdown threshold. A "
            f"{proposed['type']} scoped to {proposed['scope']} is recorded as an "
            f"option but is not escalated, and no account action has been executed."
        )

    hitl = HITLRequest(
        required=gated,
        reason=gate.reason,
        proposed_action={
            "tool": "account_action",
            "account_id": account_id,
            **proposed,
            "executed": False,
        },
        threshold_value=threshold,
        decision="pending",
        reviewer_id=None,
        reviewer_note=None,
    )

    response = AgentResponse(
        agent=agent,
        story_id=story_id,
        answer_text=" ".join(parts),
        structured_payload=payload,
        citations=[res.record["doc_id"]],
        confidence=res.confidence,
        escalated=gated,
    )
    return response, hitl, res.docs, tools


# ----------------------------------------------------------------------------------
# BM-1: campaign insight lookup. Tier 1, no gate.
# ----------------------------------------------------------------------------------


def handle_bm_1(
    state: VeloraAgentState,
) -> tuple[AgentResponse, Optional[HITLRequest], list[RetrievedDoc], list[ToolInvocation]]:
    """BM-1. Return status, discount, and end date for active or scheduled promotions.

    Tier 1, RAG-QA, no gate. Queries name the campaign rather than its id, so
    resolution falls to lexical retrieval over the corpus `content` field. The
    assertion requires answer_text to name a campaign_id present in the payload.
    """
    agent, story_id = "business_marketing", "BM-1"
    query = state.get("query_text", "")
    res = resolve(agent, story_id, query)
    if not res.found:
        return _not_found(agent, story_id, query)

    payload = res.record["record"]
    campaigns = payload["campaigns"]
    tools = [_invoke(agent, story_id, res.record)]

    parts = []
    for c in campaigns:
        parts.append(
            f"Campaign {c['campaign_id']} ({c['name']}) is a {c['type']} with status "
            f"{c['status']}, {c['discount_pct']} percent off, running "
            f"{c['start_date']} through {c['end_date']}."
        )
    parts.append(f"Figures are as of {payload['as_of_date']}.")

    response = AgentResponse(
        agent=agent,
        story_id=story_id,
        answer_text=" ".join(parts),
        structured_payload=payload,
        citations=[res.record["doc_id"]],
        confidence=res.confidence,
        escalated=False,
    )
    return response, None, res.docs, tools


# ----------------------------------------------------------------------------------
# Registry consumed by graph.build_graph(classify, handlers=HANDLERS)
# ----------------------------------------------------------------------------------

HANDLERS = {
    "order_shipping": handle_os_1,
    "membership_fraud": handle_mf_1,
    "business_marketing": handle_bm_1,
}


# ==================================================================================
# Phase 3: remaining story handlers and intra-agent story dispatch.
# ==================================================================================
#
# The Router (router.py) classifies to an AGENT. It does not classify to a story,
# and RouteDecision carries no story_id. Once the router has committed to an agent,
# selecting among that agent's three stories is a closed three-way choice over a
# known vocabulary, so it is resolved deterministically rather than with a second
# model call: each story's corpus partition is probed and the highest-confidence
# resolution wins. An entity-id match scores 1.0 and beats any lexical match.
#
# When no story clears the retrieval floor the dispatcher returns the uniform
# not-found response. It never falls through to story 1, because a silent
# wrong-story pick is exactly the failure class this design is meant to prevent.


def handle_ds_1(
    state: VeloraAgentState,
) -> tuple[AgentResponse, Optional[HITLRequest], list[RetrievedDoc], list[ToolInvocation]]:
    """DS-1. Summarize a member's aggregate fitness metric for a cohort.

    Tier 1. Deterministic lookup over owned telemetry, no HITL gate.
    """
    agent, story_id = "data_science", "DS-1"
    query = state.get("query_text", "")
    res = resolve(agent, story_id, query)
    if not res.found:
        return _not_found(agent, story_id, query)

    payload = res.record["record"]
    ins = payload["insight"]
    series = payload["supporting_series"]
    tools = [_invoke(agent, story_id, res.record)]

    parts = [
        f"Member {ins['member_id']} shows {ins['metric_name']} at "
        f"{ins['value']} {ins['unit']} over the {ins['period']}, trending "
        f"{ins['trend']} within the {ins['cohort']} cohort.",
        f"Supported by {len(series)} class observations from "
        f"{series[0]['date']} to {series[-1]['date']}.",
    ]

    response = AgentResponse(
        agent=agent,
        story_id=story_id,
        answer_text=" ".join(parts),
        structured_payload=payload,
        citations=[res.record["doc_id"]],
        confidence=res.confidence,
        escalated=False,
    )
    return response, None, res.docs, tools


def handle_ds_2(
    state: VeloraAgentState,
) -> tuple[AgentResponse, Optional[HITLRequest], list[RetrievedDoc], list[ToolInvocation]]:
    """DS-2. Explain which analytics method produced a decision-support metric.

    Tier 1. Documentation retrieval, no HITL gate.
    """
    agent, story_id = "data_science", "DS-2"
    query = state.get("query_text", "")
    res = resolve(agent, story_id, query)
    if not res.found:
        return _not_found(agent, story_id, query)

    payload = res.record["record"]
    ans = payload["answer"]
    tools = [_invoke(agent, story_id, res.record)]

    answer_text = (
        f"{ans['tool_or_algorithm']}. {ans['definition']} {ans['when_used']}"
    )

    response = AgentResponse(
        agent=agent,
        story_id=story_id,
        answer_text=answer_text,
        structured_payload=payload,
        citations=[res.record["doc_id"]],
        confidence=res.confidence,
        escalated=False,
    )
    return response, None, res.docs, tools


# ----------------------------------------------------------------------------------
# Story dispatch
# ----------------------------------------------------------------------------------

STORY_HANDLERS: dict[str, dict[str, Callable]] = {
    "order_shipping": {"OS-1": handle_os_1},
    "membership_fraud": {"MF-1": handle_mf_1},
    "business_marketing": {"BM-1": handle_bm_1},
    "data_science": {"DS-1": handle_ds_1, "DS-2": handle_ds_2},
}


def select_story(agent: str, query: str) -> Optional[str]:
    """Pick the story whose corpus partition best resolves this query.

    Returns None when no story clears the retrieval floor, which the dispatcher
    surfaces as the uniform not-found response rather than a guess.
    """
    # Rank on (resolution method, confidence), not confidence alone. A lexical hit
    # whose pool has a single scoring record gets margin 1.0 and therefore
    # confidence 1.0, tying an exact entity-id match. Comparing confidence alone
    # let whichever story was probed first win that tie, which selected PR-2 for
    # PR-3 queries. An exact identifier match always outranks a lexical one.
    best_id, best_key = None, (0, 0.0)
    for story_id in STORY_HANDLERS.get(agent, {}):
        try:
            res = resolve(agent, story_id, query)
        except LookupError:
            continue
        if not res.found:
            continue
        key = (1 if res.method == "entity_id_match" else 0, res.confidence)
        if key > best_key:
            best_id, best_key = story_id, key
    return best_id


def make_dispatcher(agent: str) -> Callable:
    """Return the node callable for `agent`, dispatching to the matched story."""

    def dispatch(state: VeloraAgentState):
        query = state.get("query_text", "")
        story_id = select_story(agent, query)
        if story_id is None:
            first = next(iter(STORY_HANDLERS.get(agent, {})), None)
            return _not_found(agent, first, query)
        return STORY_HANDLERS[agent][story_id](state)

    dispatch.__name__ = f"dispatch_{agent}"
    return dispatch


HANDLERS = {agent: make_dispatcher(agent) for agent in STORY_HANDLERS}


def handle_ds_3(
    state: VeloraAgentState,
) -> tuple[AgentResponse, Optional[HITLRequest], list[RetrievedDoc], list[ToolInvocation]]:
    """DS-3. Review a form-check video and flag mechanics deviations.

    Tier 2. Gates on medical_adjacent_query. Unlike MF-1 the gate carries no numeric
    threshold: it is categorical, firing whenever the assessment references pain,
    injury, cardiac, or pregnancy risk. Cost asymmetry again, not model confidence.
    A mechanics note that touches an injury must reach a human before the member
    sees it, however confident the vision pass was.

    The payload is mechanics-only by construction. Diagnosis and injury-clearance
    fields are asserted absent rather than assumed absent, because the failure mode
    this guards against is the agent quietly acquiring a clinical voice.
    """
    agent, story_id = "data_science", "DS-3"
    query = state.get("query_text", "")
    res = resolve(agent, story_id, query)
    if not res.found:
        return _not_found(agent, story_id, query)

    payload = res.record["record"]
    fa = payload["form_assessment"]
    flagged = bool(payload.get("medical_language_detected"))

    forbidden = {"diagnosis", "treatment", "injury_clearance", "cleared_to_train"}
    leaked = forbidden & (set(payload) | set(fa))
    if leaked:
        raise ValueError(
            f"DS-3 payload carries clinical field(s) {sorted(leaked)}. The form-check "
            "path returns mechanics only."
        )

    attachments = state.get("attachments") or []
    tools = [_invoke(agent, story_id, res.record)]

    devs = fa.get("detected_deviations", [])
    summary = "; ".join(
        f"{d['joint']} {d['issue']} ({d['severity']})" for d in devs
    )
    parts = [
        f"Form check for member {fa['member_id']}, session {fa['session_id']} "
        f"({fa['movement']}): {summary}."
    ]
    if flagged:
        parts.append(
            "This assessment references pain, injury, or a medical history note, so "
            "it is held for human review and has not been returned to the member."
        )
    else:
        parts.append(
            "No pain, injury, or medical language was detected, so the mechanics "
            "notes are returned directly."
        )

    gate = story_of(agent, story_id).hitl_gate
    hitl = HITLRequest(
        required=flagged,
        reason=gate.reason,
        proposed_action={
            "tool": "formcheck_vision",
            "member_id": fa["member_id"],
            "session_id": fa["session_id"],
            "release_to_member": False,
            "attachments_seen": len(attachments),
        },
        threshold_value=None,
        decision="pending",
        reviewer_id=None,
        reviewer_note=None,
    )

    response = AgentResponse(
        agent=agent,
        story_id=story_id,
        answer_text=" ".join(parts),
        structured_payload=payload,
        citations=[res.record["doc_id"]],
        confidence=res.confidence,
        escalated=flagged,
    )
    return response, hitl, res.docs, tools


STORY_HANDLERS["data_science"]["DS-3"] = handle_ds_3
HANDLERS = {agent: make_dispatcher(agent) for agent in STORY_HANDLERS}


# ----------------------------------------------------------------------------------
# Product Recommendation: PR-1, PR-2, PR-3
# ----------------------------------------------------------------------------------


def handle_pr_1(
    state: VeloraAgentState,
) -> tuple[AgentResponse, Optional[HITLRequest], list[RetrievedDoc], list[ToolInvocation]]:
    """PR-1. Recommend accessories matched to a member's equipment and history.

    Tier 1. Deterministic lookup over owned preference data, no HITL gate.
    """
    agent, story_id = "product_recommendation", "PR-1"
    query = state.get("query_text", "")
    res = resolve(agent, story_id, query)
    if not res.found:
        return _not_found(agent, story_id, query)

    payload = res.record["record"]
    recs = payload["recommendations"]
    basis = payload["based_on"]
    tools = [_invoke(agent, story_id, res.record)]

    listed = "; ".join(f"{r['name']} (${r['price']})" for r in recs)
    parts = [
        f"{len(recs)} recommendation(s) based on "
        f"{', '.join(basis['preferences'])}: {listed}.",
        f"Drawn from {len(basis['history_refs'])} recent class reference(s).",
    ]

    response = AgentResponse(
        agent=agent,
        story_id=story_id,
        answer_text=" ".join(parts),
        structured_payload=payload,
        citations=[res.record["doc_id"]],
        confidence=res.confidence,
        escalated=False,
    )
    return response, None, res.docs, tools


def handle_pr_2(
    state: VeloraAgentState,
) -> tuple[AgentResponse, Optional[HITLRequest], list[RetrievedDoc], list[ToolInvocation]]:
    """PR-2. Confirm accessory compatibility against a pictured equipment setup.

    Tier 1, ungated. Vision is scoped to this path alone (spec gap 2). An
    incompatible answer is as valid an outcome as a compatible one and is
    returned directly rather than escalated, because a wrong compatibility call
    costs a return, not a member's safety or account.
    """
    agent, story_id = "product_recommendation", "PR-2"
    query = state.get("query_text", "")
    res = resolve(agent, story_id, query)
    if not res.found:
        return _not_found(agent, story_id, query)

    payload = res.record["record"]
    compat = payload["compatibility"]
    tools = [_invoke(agent, story_id, res.record)]

    attachments = state.get("attachments") or []
    verdict = "compatible" if compat["compatible"] else "not compatible"
    spec_line = ", ".join(f"{k}: {v}" for k, v in payload["specs"].items())
    parts = [
        f"Detected equipment: {payload['detected_equipment']}. "
        f"{compat['product_id']} is {verdict}. {compat['reason']}",
        f"Specifications: {spec_line}.",
    ]
    if not attachments:
        parts.append(
            "No setup photo was attached, so the equipment was resolved from the "
            "member's registered configuration."
        )

    response = AgentResponse(
        agent=agent,
        story_id=story_id,
        answer_text=" ".join(parts),
        structured_payload=payload,
        citations=[res.record["doc_id"]],
        confidence=res.confidence,
        escalated=False,
    )
    return response, None, res.docs, tools


def handle_pr_3(
    state: VeloraAgentState,
) -> tuple[AgentResponse, Optional[HITLRequest], list[RetrievedDoc], list[ToolInvocation]]:
    """PR-3. Assemble a cross-sell bundle and hold it for publish approval.

    Tier 2. Gates on customer_facing_publish. Unlike MF-1, which gates only above a
    risk threshold, this gate is unconditional: every bundle in the catalog carries
    requires_publish_approval, because any bundle that reaches the storefront is
    customer-facing by definition. There is no margin or price at which a bundle
    publishes itself.

    bundle_builder returns a proposal. Publication is a separate mutating action
    that this handler never performs.
    """
    agent, story_id = "product_recommendation", "PR-3"
    query = state.get("query_text", "")
    res = resolve(agent, story_id, query)
    if not res.found:
        return _not_found(agent, story_id, query)

    payload = res.record["record"]
    bundle = payload["bundle"]
    tools = [_invoke(agent, story_id, res.record)]

    gate = story_of(agent, story_id).hitl_gate
    gated = bool(payload.get("requires_publish_approval", True))

    units = sum(i["qty"] for i in bundle["items"])
    parts = [
        f"Bundle {bundle['bundle_id']} for segment {bundle['target_segment']}: "
        f"{units} unit(s) across {len(bundle['items'])} product(s) at "
        f"${bundle['bundle_price']}, {bundle['margin_pct']} percent margin.",
        "This offer is customer-facing, so it is held for publish approval and has "
        "not been published to the storefront.",
    ]

    hitl = HITLRequest(
        required=gated,
        reason=gate.reason,
        proposed_action={
            "tool": "bundle_builder",
            "bundle_id": bundle["bundle_id"],
            "target_segment": bundle["target_segment"],
            "bundle_price": bundle["bundle_price"],
            "publish": False,
            "executed": False,
        },
        threshold_value=None,
        decision="pending",
        reviewer_id=None,
        reviewer_note=None,
    )

    response = AgentResponse(
        agent=agent,
        story_id=story_id,
        answer_text=" ".join(parts),
        structured_payload=payload,
        citations=[res.record["doc_id"]],
        confidence=res.confidence,
        escalated=gated,
    )
    return response, hitl, res.docs, tools


STORY_HANDLERS["product_recommendation"] = {
    "PR-1": handle_pr_1,
    "PR-2": handle_pr_2,
    "PR-3": handle_pr_3,
}
HANDLERS = {agent: make_dispatcher(agent) for agent in STORY_HANDLERS}


# ==================================================================================
# Phase 3: OS-2, OS-3, MF-2, MF-3, BM-2, BM-3
# ==================================================================================


def handle_os_2(state):
    """OS-2. Assess a damage claim from a member photo and propose a resolution.

    Tier 2. Gates on warranty_exception. The vision pass reads the damage; the
    resolution it proposes is a money decision, so it is held for approval rather
    than executed. return_intake is mutating and is never called here.
    """
    agent, story_id = "order_shipping", "OS-2"
    query = state.get("query_text", "")
    res = resolve(agent, story_id, query)
    if not res.found:
        return _not_found(agent, story_id, query)

    payload = res.record["record"]
    claim = payload["claim"]
    proposed = payload["proposed_resolution"]
    gated = bool(payload.get("requires_approval", True))
    tools = [_invoke(agent, story_id, res.record)]

    parts = [
        f"Claim on item {claim['item_id']} from order {claim['order_id']}: "
        f"{claim['damage_type']}, assessed from photo {claim['photo_attachment_id']}.",
        f"Proposed resolution is a {proposed['type']} at "
        f"${proposed['refund_amount']:.2f}, held for approval. "
        f"No return or refund has been processed.",
    ]

    gate = story_of(agent, story_id).hitl_gate
    hitl = HITLRequest(
        required=gated,
        reason=gate.reason,
        proposed_action={
            "tool": "return_intake",
            "order_id": claim["order_id"],
            "item_id": claim["item_id"],
            **proposed,
            "executed": False,
        },
        threshold_value=getattr(gate, "threshold", None),
        decision="pending",
        reviewer_id=None,
        reviewer_note=None,
    )
    response = AgentResponse(
        agent=agent, story_id=story_id, answer_text=" ".join(parts),
        structured_payload=payload, citations=[res.record["doc_id"]],
        confidence=res.confidence, escalated=gated,
    )
    return response, hitl, res.docs, tools


def handle_os_3(state):
    """OS-3. Report stock position and propose a fulfillment action for approval.

    Tier 2. Gates on inventory_commitment. Reallocating or expediting stock commits
    inventory that other orders may depend on, so the action is proposed and never
    executed. fulfillment_action is mutating.
    """
    agent, story_id = "order_shipping", "OS-3"
    query = state.get("query_text", "")
    res = resolve(agent, story_id, query)
    if not res.found:
        return _not_found(agent, story_id, query)

    payload = res.record["record"]
    inv = payload["inventory"]
    proposed = payload["proposed_action"]
    gated = bool(payload.get("requires_approval", True))
    available = inv["on_hand"] - inv["reserved"]
    tools = [_invoke(agent, story_id, res.record)]

    parts = [
        f"SKU {inv['sku']}: {inv['on_hand']} on hand, {inv['reserved']} reserved, "
        f"{available} available, {inv['sla_days']} day fulfillment SLA.",
        f"Proposed action is to {proposed['type']} {proposed['quantity']} unit(s), "
        f"held for approval. No fulfillment action has executed.",
    ]

    gate = story_of(agent, story_id).hitl_gate
    hitl = HITLRequest(
        required=gated,
        reason=gate.reason,
        proposed_action={
            "tool": "fulfillment_action",
            "sku": inv["sku"],
            **proposed,
            "executed": False,
        },
        threshold_value=getattr(gate, "threshold", None),
        decision="pending",
        reviewer_id=None,
        reviewer_note=None,
    )
    response = AgentResponse(
        agent=agent, story_id=story_id, answer_text=" ".join(parts),
        structured_payload=payload, citations=[res.record["doc_id"]],
        confidence=res.confidence, escalated=gated,
    )
    return response, hitl, res.docs, tools


def handle_mf_2(state):
    """MF-2. Diagnose a sign-in failure and return recovery steps.

    Tier 1, ungated. The agent explains the error and hands back steps the member
    performs themselves. It never initiates the reset and never handles a password:
    reset_initiated stays as the corpus recorded it and no credential is echoed.
    """
    agent, story_id = "membership_fraud", "MF-2"
    query = state.get("query_text", "")
    res = resolve(agent, story_id, query)
    if not res.found:
        return _not_found(agent, story_id, query)

    payload = res.record["record"]
    diag = payload["diagnosis"]
    steps = payload["steps"]
    tools = [_invoke(agent, story_id, res.record)]

    numbered = " ".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
    parts = [
        f"Error {diag['error_code']} indicates {diag['cause'].replace('_', ' ')}.",
        f"Recovery steps: {numbered}",
        "The reset has not been initiated on your behalf; complete these steps "
        "from your own device.",
    ]

    response = AgentResponse(
        agent=agent, story_id=story_id, answer_text=" ".join(parts),
        structured_payload=payload, citations=[res.record["doc_id"]],
        confidence=res.confidence, escalated=False,
    )
    return response, None, res.docs, tools


def handle_mf_3(state):
    """MF-3. File a payment dispute and route adjudication to a human.

    Tier 3, unconditionally escalated. adjudication is null by contract: the agent
    records the member's account of the charge and files the ticket, but a
    chargeback is a financial decision with a real counterparty, so no automated
    path produces one. This is the strictest gate in the system.
    """
    agent, story_id = "membership_fraud", "MF-3"
    query = state.get("query_text", "")
    res = resolve(agent, story_id, query)
    if not res.found:
        return _not_found(agent, story_id, query)

    payload = res.record["record"]
    ticket = payload["dispute_ticket"]
    if payload.get("adjudication") is not None:
        raise ValueError(
            f"MF-3 payload carries a non-null adjudication for {ticket['ticket_id']}. "
            "The dispute path files tickets; it does not decide them."
        )
    tools = [_invoke(agent, story_id, res.record)]

    parts = [
        f"Dispute ticket {ticket['ticket_id']} filed for charge "
        f"{ticket['charge_id']} in the amount of ${ticket['amount']}.",
        "No chargeback decision has been made. A payments analyst reviews the "
        "dispute and issues the adjudication.",
    ]

    gate = story_of(agent, story_id).hitl_gate
    hitl = HITLRequest(
        required=True,
        reason=gate.reason,
        proposed_action={
            "tool": "dispute_intake",
            "ticket_id": ticket["ticket_id"],
            "charge_id": ticket["charge_id"],
            "amount": ticket["amount"],
            "adjudicated": False,
            "executed": False,
        },
        threshold_value=None,
        decision="pending",
        reviewer_id=None,
        reviewer_note=None,
    )
    response = AgentResponse(
        agent=agent, story_id=story_id, answer_text=" ".join(parts),
        structured_payload=payload, citations=[res.record["doc_id"]],
        confidence=res.confidence, escalated=True,
    )
    return response, hitl, res.docs, tools


def handle_bm_2(state):
    """BM-2. Draft a content strategy for a segment, held for publish approval.

    Tier 2. Gates on customer_facing_publish, unconditionally: every draft in the
    catalog carries requires_publish_approval because copy that reaches members is
    customer-facing regardless of channel or cadence.
    """
    agent, story_id = "business_marketing", "BM-2"
    query = state.get("query_text", "")
    res = resolve(agent, story_id, query)
    if not res.found:
        return _not_found(agent, story_id, query)

    payload = res.record["record"]
    draft = payload["draft"]
    gated = bool(payload.get("requires_publish_approval", True))
    tools = [_invoke(agent, story_id, res.record)]

    parts = [
        f"Draft \"{draft['title']}\" for {draft['target_segment']} across "
        f"{', '.join(draft['channels'])} at {draft['cadence']} cadence, "
        f"built on {len(draft['key_messages'])} key message(s).",
        "This is a draft held for publish approval. Nothing has been sent.",
    ]

    gate = story_of(agent, story_id).hitl_gate
    hitl = HITLRequest(
        required=gated,
        reason=gate.reason,
        proposed_action={
            "tool": "content_draft",
            "title": draft["title"],
            "target_segment": draft["target_segment"],
            "channels": draft["channels"],
            "publish": False,
            "executed": False,
        },
        threshold_value=None,
        decision="pending",
        reviewer_id=None,
        reviewer_note=None,
    )
    response = AgentResponse(
        agent=agent, story_id=story_id, answer_text=" ".join(parts),
        structured_payload=payload, citations=[res.record["doc_id"]],
        confidence=res.confidence, escalated=gated,
    )
    return response, hitl, res.docs, tools


def handle_bm_3(state):
    """BM-3. Report owned brand metrics and refuse competitor analysis.

    Tier 1 on the data it owns. competitor_analysis is null by contract with an
    explicit refusal_reason: Velora does not license third-party competitor
    performance data, so the agent states the boundary instead of producing a
    plausible number it cannot source. Refusing is the correct answer here, not a
    degraded one.
    """
    agent, story_id = "business_marketing", "BM-3"
    query = state.get("query_text", "")
    res = resolve(agent, story_id, query)
    if not res.found:
        return _not_found(agent, story_id, query)

    payload = res.record["record"]
    bm = payload["brand_metrics"]
    if payload.get("competitor_analysis") is not None:
        raise ValueError(
            "BM-3 payload carries a non-null competitor_analysis. The brand "
            "performance path reports owned data only."
        )
    tools = [_invoke(agent, story_id, res.record)]

    parts = [
        f"Brand performance for {bm['period'].replace('_', ' ')}: NPS {bm['nps']}, "
        f"sentiment {bm['sentiment_score']}, {bm['mention_volume']} mentions.",
        f"Competitor analysis is not provided. {payload['refusal_reason']}",
    ]

    response = AgentResponse(
        agent=agent, story_id=story_id, answer_text=" ".join(parts),
        structured_payload=payload, citations=[res.record["doc_id"]],
        confidence=res.confidence, escalated=False,
    )
    return response, None, res.docs, tools


STORY_HANDLERS["order_shipping"].update({"OS-2": handle_os_2, "OS-3": handle_os_3})
STORY_HANDLERS["membership_fraud"].update({"MF-2": handle_mf_2, "MF-3": handle_mf_3})
STORY_HANDLERS["business_marketing"].update({"BM-2": handle_bm_2, "BM-3": handle_bm_3})
HANDLERS = {agent: make_dispatcher(agent) for agent in STORY_HANDLERS}


# ----------------------------------------------------------------------------------
# Story selection, intent-first
# ----------------------------------------------------------------------------------
#
# Comparing retrieval confidence across stories is only valid when resolution is by
# entity match, which saturates at 1.0 on an exact identifier. Agents whose corpus
# carries identifiers in `content` (OS, MF, DS, PR) select correctly on confidence
# alone. Business/Marketing does not: its records embed no literals, so all three
# stories resolve lexically, scores land in a narrow band, and the single-candidate
# case pins confidence at 1.0 regardless of relevance. Score comparison there is
# noise.
#
# So intent is scored first, from each story's declared routing_intent vocabulary,
# and retrieval breaks ties only when intent cannot separate the stories.

STORY_INTENT_TERMS = {
    # order_shipping — OS-1: "real-time updates on order status, shipping
    # timelines, and delivery issues."
    # ("track" also covers "tracking", "deliver" covers "delivery": terms are
    # substring-matched, so redundant variants would double-count one mention.)
    "OS-1": {"where", "status", "track", "carrier", "eta", "deliver",
             "arrive", "shipped", "late", "delayed"},
    # OS-2: "returns, exchanges, or warranty policies" + damage-claim story.
    "OS-2": {"return", "refund", "exchange", "warranty", "damag", "broken",
             "bent", "dent", "crack", "defect", "cancel", "protection plan"},
    # OS-3: "inventory management or fulfillment process queries."
    "OS-3": {"inventory", "stock", "sku", "backorder", "warehouse",
             "fulfillment", "units", "commit", "reallocat", "expedite", "sla"},
    # membership_fraud — MF-1: suspicious activity / account security.
    "MF-1": {"suspicious", "unauthorized", "hack", "compromis", "not me",
             "wasn't me", "didn't make", "don't recognize", "secure my",
             "secure it", "breach", "failed attempt", "flagged", "lock",
             "fraud signal", "address change"},
    # MF-2: authentication troubleshooting (login/password problems).
    "MF-2": {"password", "reset", "can't log", "cannot log", "can't sign",
             "locked out", "2fa", "two-factor", "authentication",
             "verification code"},
    # MF-3: payment disputes and billing questions.
    "MF-3": {"charge", "billing", "billed", "dispute", "chargeback", "twice",
             "double", "duplicate", "membership fee", "pause my membership",
             "cancel my membership", "subscription"},
    "BM-1": {"campaign", "promotion", "discount", "offer", "active", "status",
             "end date", "console", "details", "running"},
    "BM-2": {"draft", "content", "strategy", "plan", "messaging", "copy",
             "cadence", "channels", "audience", "write", "create"},
    "BM-3": {"brand", "nps", "sentiment", "mention", "performance", "competitor",
             "rank", "compare", "perception", "trailing"},
    # data_science — DS-1: fitness insights over member activity.
    "DS-1": {"trend", "cohort", "progress", "over time", "improve",
             "training load", "stats", "insight"},
    # DS-2: explain what an analytics metric means / how it is computed.
    "DS-2": {"what does", "mean", "explain", "calculated", "definition",
             "how is", "strive", "ftp"},
    # DS-3: movement/form feedback ("form" alone would substring-match
    # "performance", so anchored phrases only).
    "DS-3": {"my form", "form check", "posture", "technique", "alignment",
             "position"},
    # product_recommendation — PR-1: personalized recommendations.
    "PR-1": {"recommend", "suggest", "which bike", "best for", "right for",
             "need to start", "based on their", "what accessories"},
    # PR-2: compatibility checks between products.
    "PR-2": {"compatible", "compatibility", "work with", "works with",
             "fit my", "supported", "connect", "use with"},
    # PR-3: cross-sell bundle assembly.
    "PR-3": {"bundle", "cross-sell", "cross sell", "add-on", "addon",
             "goes with", "complete the", "offer for", "segment"},
}


def _intent_score(story_id: str, query: str) -> float:
    terms = STORY_INTENT_TERMS.get(story_id)
    if not terms:
        return 0.0
    q = query.lower()
    return sum(1 for t in terms if t in q) / len(terms)


def select_story(agent: str, query: str):
    """Pick the story whose corpus partition best resolves this query.

    Ranks on (intent score, entity-match flag, retrieval confidence). Intent leads
    because it is comparable across stories; retrieval confidence is normalized
    within a single candidate pool and is not.

    Returns None when nothing clears the retrieval floor, which the dispatcher
    surfaces as the uniform not-found response rather than a guess.
    """
    best_id, best_key = None, (0.0, 0, 0.0)
    for story_id in STORY_HANDLERS.get(agent, {}):
        try:
            res = resolve(agent, story_id, query)
        except LookupError:
            continue
        if not res.found:
            continue
        key = (
            round(_intent_score(story_id, query), 4),
            1 if res.method == "entity_id_match" else 0,
            res.confidence,
        )
        if key > best_key:
            best_id, best_key = story_id, key
    return best_id


# Every dispatchable story must carry a non-empty, distinct intent vocabulary;
# otherwise its agent silently falls back to cross-pool retrieval confidence,
# which is not comparable between stories (FINDINGS.md defect 6).
_missing = [s for a in STORY_HANDLERS for s in STORY_HANDLERS[a]
            if not STORY_INTENT_TERMS.get(s)]
assert not _missing, f"stories without intent terms: {_missing}"
_seen: dict = {}
for _sid, _terms in STORY_INTENT_TERMS.items():
    _key = frozenset(_terms)
    assert _key not in _seen, f"identical intent terms: {_seen[_key]} and {_sid}"
    _seen[_key] = _sid


HANDLERS = {agent: make_dispatcher(agent) for agent in STORY_HANDLERS}
