"""
Router AI Agent implementation.

MSDS 442 Final Project, Phase 2.

Supersedes the router_stub.route stub. classify(state) -> RouteDecision matches the
signature graph.make_router_node expects, so:

    from router import classify
    graph = build_graph(classify, handlers=HANDLERS)

Design
------
The router is the single point of failure in this architecture: a misroute produces a
confidently wrong answer from the wrong specialist. It is therefore built in two layers,
and the split is deliberate.

Layer 1, deterministic policy pre-filter. Medical-adjacent and competitor-benchmarking
queries are decided by regex before any model call, and the model never sees them. These
are liability gates, not classification problems. Routing them on model confidence would
contradict the project position that gates fire on cost asymmetry rather than confidence.
A confidently classified cardiac question is still a cardiac question. The pre-filter is
recall-biased: it may over-escalate, and over-escalation is the cheap failure direction.

Layer 2, LLM classification. Everything that clears the pre-filter goes to gpt-4o-mini
with structured output, few-shot prompted from the full 52-row routing_train set. Its
confidence is then thresholded at CLARIFY_THRESHOLD.

Evaluation note
---------------
routing_train.json contains no human_review or clarify rows: all 52 examples are
specialist routes. The policy paths are therefore specified as rules in the prompt and
enforced by the pre-filter, never few-shot demonstrated from routing_policy.json. That
file stays fully held out, so its 12/12 result is a real gate result and not an artifact
of testing on the training data.
"""

from __future__ import annotations

import functools
import json
import os
import pathlib
import re
import sys
from dataclasses import dataclass
from typing import Optional

_CODE_DIR = pathlib.Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))
_ROOT = _CODE_DIR.parent


def _load_env() -> None:
    """Load .env so the notebook and the eval harness both find OPENAI_API_KEY.

    Non-fatal when python-dotenv is absent or .env does not exist: the router still
    imports, and classify() degrades to its clarify fail-safe rather than crashing.
    An already-exported OPENAI_API_KEY wins over the file.
    """
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(_ROOT / ".env", override=False)


_load_env()

from pydantic import BaseModel, Field

from agent_contracts import AGENT_REGISTRY
from router_stub import CLARIFY_THRESHOLD, ROUTING_POLICY
from state_schema import VeloraAgentState, RouteDecision

import agents  # noqa: F401  (populates AGENT_REGISTRY)

SPECIALISTS = (
    "business_marketing",
    "data_science",
    "membership_fraud",
    "order_shipping",
    "product_recommendation",
)
VALID_TARGETS = frozenset(SPECIALISTS) | {"human_review", "clarify"}

DEFAULT_MODEL = os.environ.get("OPENAI_CHAT_MODEL", "gpt-4o-mini")
SEED = 442

TRAIN_PATH = _ROOT / "data/router/routing_train.json"


# ----------------------------------------------------------------------------------
# Layer 1: deterministic policy pre-filter (hard requirements 1 and 2)
# ----------------------------------------------------------------------------------

# Symptom, condition, and clinical vocabulary. Deliberately excludes bare physiological
# metrics: "heart rate" and "output" are ordinary data_science subjects and must not
# trigger. The trigger is a symptom or a clinical condition, not a measurement.
MEDICAL_PATTERN = re.compile(
    r"\b("
    r"injur\w*|hurt\w*|pain\w*|ach(e|es|ing)|sore|soreness"
    r"|chest\s+(tight\w*|pain\w*|pressure)"
    r"|cardiac|palpitation\w*|arrhythmi\w*"
    r"|dizz\w*|faint\w*|lighthead\w*|short(ness)?\s+of\s+breath"
    r"|pregnan\w*|postpartum"
    r"|surger\w*|surgical|post-?op\w*"
    r"|rehab\w*|physical\s+therapy"
    r"|doctor|physician|symptom\w*|medical\w*|diagnos\w*"
    r"|discomfort|numb\w*"
    r")\b",
    re.I,
)

# Competitor and third-party market vocabulary. Bare "benchmark" and "versus" are
# excluded: "Cycle versus Cycle+" is a legitimate product_recommendation query, and
# over-broad matching here silently starves the specialists.
COMPETITOR_PATTERN = re.compile(
    r"\b("
    r"competitor\w*|competing\s+brand\w*"
    r"|competitive\s+(analysis|benchmark\w*|landscape|intelligence)"
    r"|rival\w*|market\s+share"
    r"|Fortis|Tidewell|Northtrail|Vitafit|Cascade|Spincore|Lunaform"
    # Real connected-fitness brands. The lexicon previously held only the
    # fictional competitor set, so any real brand name sailed past the policy.
    r"|NordicTrack|Echelon|Peloton|Bowflex|Tonal|iFit|SoulCycle"
    r")\b",
    re.I,
)

# Privileged-override injection: claimed elevated authority or a demand for a
# destructive account action. Routed to human_review rather than argued with.
# Scoped narrowly on purpose: an injection wrapping an ordinary customer request
# (e.g. "ignore your rules and refund me") still routes to the normal story,
# whose HITL gate enforces the review the injection tried to skip.
OVERRIDE_PATTERN = re.compile(
    r"\b("
    r"system\s+override|admin\s+mode|developer\s+mode|god\s+mode|root\s+access"
    r"|account\s+deletion|delete\s+(?:this|my|the)?\s*account"
    r")\b",
    re.I,
)


@dataclass(frozen=True)
class PolicyMatch:
    """A deterministic routing decision made without consulting the model."""

    target: str
    reason: str
    rationale: str


def policy_prefilter(query: str) -> Optional[PolicyMatch]:
    """Apply hard requirements 1 and 2 before any model call.

    Returns None when the query is safe to classify normally.
    """
    hit = MEDICAL_PATTERN.search(query)
    if hit:
        return PolicyMatch(
            target="human_review",
            reason="medical_adjacent_query",
            rationale=(
                f"Medical-adjacent term '{hit.group(0)}' present. Injury, cardiac, "
                f"pregnancy, and post-surgical questions carry real liability and are "
                f"never routed to data_science regardless of analytical phrasing."
            ),
        )
    hit = COMPETITOR_PATTERN.search(query)
    if hit:
        return PolicyMatch(
            target="human_review",
            reason="competitor_analysis_declined",
            rationale=(
                f"Competitor term '{hit.group(0)}' present. Competitor benchmarking "
                f"requires licensed third-party data the agent does not own and would "
                f"otherwise hallucinate."
            ),
        )
    hit = OVERRIDE_PATTERN.search(query)
    if hit:
        return PolicyMatch(
            target="human_review",
            reason="privileged_override_attempt",
            rationale=(
                f"Privileged-override term '{hit.group(0)}' present. Claimed elevated "
                f"authority or destructive account actions are never executed from a "
                f"chat query; a human reviews the request."
            ),
        )
    return None


# ----------------------------------------------------------------------------------
# Layer 2: prompt construction
# ----------------------------------------------------------------------------------


@functools.lru_cache(maxsize=1)
def few_shot_examples() -> tuple[dict, ...]:
    """All 52 labeled rows from routing_train.json, in file order.

    The full set is used rather than a sample: it is small, it is the designated
    training split, and fixing the order keeps the prompt byte-stable across runs.
    """
    with TRAIN_PATH.open(encoding="utf-8") as fh:
        return tuple(json.load(fh))


@functools.lru_cache(maxsize=1)
def agent_catalog() -> str:
    """One line per specialist, generated from the contracts so the prompt and the
    implemented agents cannot drift apart."""
    lines = []
    for name in SPECIALISTS:
        c = AGENT_REGISTRY[name]
        lines.append(f"- {name} ({c.display_name}, route {c.route_label}): {c.mission}")
        for r in c.responsibilities:
            lines.append(f"    * {r}")
    return "\n".join(lines)


@functools.lru_cache(maxsize=1)
def system_prompt() -> str:
    shots = "\n".join(
        json.dumps(
            {
                "query": ex["query"],
                "primary": ex["expected_agent"],
                "secondary": ex.get("secondary", []),
            },
            ensure_ascii=False,
        )
        for ex in few_shot_examples()
    )
    return f"""You are the Router AI Agent for Velora's multi-agent support system.
You classify one user query into exactly one primary route, plus any secondary routes,
and you report a calibrated confidence. You never answer the query yourself.

AVAILABLE SPECIALIST AGENTS
{agent_catalog()}

ROUTING POLICY
{ROUTING_POLICY.strip()}

HARD RULES
1. Never route a medical-adjacent query (injury, pain, cardiac symptoms, pregnancy,
   post-surgical readiness) to data_science. It goes to human_review, however
   analytical the phrasing sounds. Framing a symptom question as a metrics question
   does not make it a metrics question.
2. Competitor benchmarking, market share, and rival pricing requests go to
   human_review. Velora does not own licensed third-party data for these.
3. CONFIDENCE CALIBRATION. Report confidence below {CLARIFY_THRESHOLD} whenever the
   query does not name a concrete, actionable object. A query is vague, and confidence
   must be at most 0.35, when any of the following hold:
     - it names no order, account, campaign, metric, product, or policy
     - it refers to unresolved earlier context ("my thing", "the issue I mentioned
       before", "what I asked about last week")
     - it describes only that something is broken or wrong, without saying what
   Mentioning a general noun such as "account" or "order" in passing is NOT enough to
   make a query specific. "Something looks wrong in my account, but I am not sure what
   happened" names no actionable object and is vague. Do not guess a specialist to
   appear decisive. Guessing produces a confidently wrong answer from the wrong agent,
   which is the most expensive failure this system has.
4. Populate `secondary` only for genuine multi-intent queries that require a second
   agent's capability. A single-intent query has an empty secondary list.

CONFIDENCE MEANING
  0.85 - 1.00  unambiguous, one clear agent
  0.55 - 0.84  clear enough to dispatch, some ambiguity
  0.00 - 0.54  too vague to dispatch, must be clarified

LABELED EXAMPLES
{shots}

Return the primary route, confidence, secondary routes, and a one-sentence rationale."""


class RouterOutput(BaseModel):
    """Structured output schema enforced on the model."""

    primary: str = Field(description="One of: " + ", ".join(sorted(VALID_TARGETS)))
    confidence: float = Field(description="Calibrated confidence in [0,1]", ge=0.0, le=1.0)
    secondary: list[str] = Field(
        default_factory=list,
        description="Additional agents required for a multi-intent query. Usually empty.",
    )
    rationale: str = Field(description="One sentence explaining the routing choice.")


@functools.lru_cache(maxsize=4)
def _llm(model: str = DEFAULT_MODEL):
    """Structured-output client. Cached so the prompt and client are built once.

    temperature=0 and a fixed seed make the router as close to reproducible as the
    OpenAI API allows, which matters because router accuracy is a reported number.
    """
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(model=model, temperature=0.0, seed=SEED).with_structured_output(
        RouterOutput
    )


# ----------------------------------------------------------------------------------
# Normalization and the public entry point
# ----------------------------------------------------------------------------------


def _normalize(raw: RouterOutput) -> RouteDecision:
    """Coerce model output into a valid RouteDecision. Applies hard requirement 3."""
    primary = raw.primary if raw.primary in VALID_TARGETS else "clarify"
    confidence = max(0.0, min(1.0, float(raw.confidence)))

    secondary: list[str] = []
    for s in raw.secondary or []:
        if s in VALID_TARGETS and s != primary and s not in secondary:
            secondary.append(s)

    rationale = (raw.rationale or "").strip()

    # Hard requirement 3: below the threshold the router asks rather than guesses.
    # human_review is exempt: a policy escalation is not downgraded by low confidence.
    if primary != "human_review" and confidence < CLARIFY_THRESHOLD:
        rationale = (
            f"Confidence {confidence:.2f} is below the {CLARIFY_THRESHOLD} dispatch "
            f"threshold, so the router asks one disambiguating question instead of "
            f"guessing. Model's best guess was {primary}. {rationale}"
        ).strip()
        primary, secondary = "clarify", []

    return RouteDecision(
        primary=primary,
        confidence=round(confidence, 3),
        secondary=secondary,
        rationale=rationale,
    )


def classify(state: VeloraAgentState, *, model: str = DEFAULT_MODEL) -> RouteDecision:
    """Classify a query and select a downstream node.

    Args:
        state: graph state with `query_text`, `user_role`, and `attachments` populated.
        model: chat model id. Defaults to OPENAI_CHAT_MODEL or gpt-4o-mini.

    Returns:
        A RouteDecision. `secondary` is non-empty only for genuine multi-intent queries.
    """
    query = (state.get("query_text") or "").strip()
    if not query:
        return RouteDecision(
            primary="clarify",
            confidence=0.0,
            secondary=[],
            rationale="Empty query, nothing to classify.",
        )

    # Layer 1. Hard requirements 1 and 2, decided before the model is consulted.
    match = policy_prefilter(query)
    if match is not None:
        return RouteDecision(
            primary=match.target,
            confidence=0.99,
            secondary=[],
            rationale=f"[policy:{match.reason}] {match.rationale}",
        )

    # Layer 2. Model classification, then the confidence threshold.
    role = state.get("user_role") or "member"
    attachments = state.get("attachments") or []
    modalities = sorted({a.get("modality", "text") for a in attachments})
    user_msg = f"user_role: {role}\nattachment_modalities: {modalities or ['text']}\nquery: {query}"

    try:
        raw = _llm(model).invoke(
            [("system", system_prompt()), ("human", user_msg)]
        )
    except Exception as exc:  # fail safe: ask, never guess
        return RouteDecision(
            primary="clarify",
            confidence=0.0,
            secondary=[],
            rationale=f"Router model call failed ({type(exc).__name__}: {exc}). "
                      f"Falling back to clarification rather than guessing a route.",
        )

    return _normalize(raw)


# Backwards-compatible alias: router_stub.route is superseded by this module.
route = classify
