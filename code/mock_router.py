"""
Deterministic stand-in for the LLM router, so the service runs with no API key.

Why this exists
---------------
The deployed demo must answer a request even when OPENAI_API_KEY is absent: a
public portfolio artifact that 500s on a cold environment proves nothing. This
module provides `classify()` with the same signature and return type as
`router.classify`, backed by nearest-neighbour lookup over the 52 labelled rows
in data/router/routing_train.json instead of a model call.

What it is NOT
--------------
This is not a model and does not approximate one. It is a lexical lookup whose
only job is to keep the graph exercisable offline. Every response it produces is
labelled `mock_router` in the trace so a viewer can never mistake it for the
real routing layer. Reported router accuracy comes from run_router_evals.py
against the live model, never from this file.

Layer 1 is shared, not reimplemented: policy_prefilter is imported from router,
so the medical and competitor pre-filters behave identically in both modes. Only
Layer 2 is substituted.
"""

from __future__ import annotations

import functools
import json
import math
import pathlib
import re
import sys

_CODE_DIR = pathlib.Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))

from router import CLARIFY_THRESHOLD, VALID_TARGETS, policy_prefilter
from state_schema import VeloraAgentState, RouteDecision

_ROOT = _CODE_DIR.parent
TRAIN_PATH = _ROOT / "data" / "router" / "routing_train.json"

_STOPWORDS = frozenset(
    """a an and are as at be but by for from has have i in is it its me my
    of on or our so that the their there they this to was we were what when
    where which who will with you your can do does did how""".split()
)

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_-]*")


def _tokens(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall((text or "").lower()) if t not in _STOPWORDS]


@functools.lru_cache(maxsize=1)
def _corpus() -> tuple[tuple[frozenset[str], str, list[str]], ...]:
    """(tokens, expected_agent, secondary) for every labelled training row."""
    with TRAIN_PATH.open(encoding="utf-8") as fh:
        rows = json.load(fh)
    return tuple(
        (frozenset(_tokens(r["query"])), r["expected_agent"], list(r.get("secondary") or []))
        for r in rows
    )


@functools.lru_cache(maxsize=1)
def _idf() -> dict[str, float]:
    rows = _corpus()
    n = len(rows)
    df: dict[str, int] = {}
    for toks, _, _ in rows:
        for t in toks:
            df[t] = df.get(t, 0) + 1
    return {t: math.log(n / (1 + c)) + 1.0 for t, c in df.items()}


def _score(query_tokens: frozenset[str], row_tokens: frozenset[str]) -> float:
    """IDF-weighted overlap, normalised by the query's own weight."""
    idf = _idf()
    shared = query_tokens & row_tokens
    if not shared:
        return 0.0
    num = sum(idf.get(t, 1.0) for t in shared)
    den = sum(idf.get(t, 1.0) for t in query_tokens) or 1.0
    return num / den


def classify(state: VeloraAgentState, *, model: str | None = None) -> RouteDecision:
    """Drop-in replacement for router.classify. `model` is accepted and ignored."""
    query = (state.get("query_text") or "").strip()
    if not query:
        return RouteDecision(
            primary="clarify",
            confidence=0.0,
            secondary=[],
            rationale="[mock_router] Empty query, nothing to classify.",
        )

    # Layer 1: identical to live mode. Policy decides before anything else.
    match = policy_prefilter(query)
    if match is not None:
        return RouteDecision(
            primary=match.target,
            confidence=0.99,
            secondary=[],
            rationale=f"[policy:{match.reason}] {match.rationale}",
        )

    # Layer 2: per-agent evidence aggregation instead of a model call. A single
    # nearest row made the margin hostage to one close row from another agent,
    # which over-clarified queries whose aggregate evidence was one-sided
    # (eval hillclimb iteration 2, evals/HILLCLIMB.md). Each agent's evidence
    # is the sum of its top-K row scores, and the margin is computed between
    # agents, which is what the dispatch threshold is actually about.
    _TOP_K = 4
    qt = frozenset(_tokens(query))
    per_agent: dict[str, list[float]] = {}
    for toks, agent, _sec in _corpus():
        per_agent.setdefault(agent, []).append(_score(qt, toks))
    agg = {
        agent: sum(sorted(scores, reverse=True)[:_TOP_K])
        for agent, scores in per_agent.items()
    }
    ranked = sorted(agg.items(), key=lambda x: x[1], reverse=True)
    (best_agent, best_score), (next_agent, next_score) = ranked[0], ranked[1]

    if best_score <= 0.0:
        return RouteDecision(
            primary="clarify",
            confidence=0.0,
            secondary=[],
            rationale=(
                "[mock_router] No lexical overlap with any labelled training row. "
                "Asking rather than guessing. The live router may well classify this."
            ),
        )

    margin = 1.0 - (next_score / best_score)
    confidence = round(min(0.95, 0.45 + 0.50 * margin), 3)

    primary = best_agent if best_agent in VALID_TARGETS else "clarify"
    secondary = [next_agent] if next_score > 0.0 and next_agent in VALID_TARGETS else []

    if primary != "human_review" and confidence < CLARIFY_THRESHOLD:
        return RouteDecision(
            primary="clarify",
            confidence=confidence,
            secondary=[],
            rationale=(
                f"[mock_router] Strongest agent evidence was {best_agent}, but the margin "
                f"over {next_agent} gives confidence {confidence:.2f}, below the "
                f"{CLARIFY_THRESHOLD} dispatch threshold. Asking instead of guessing."
            ),
        )

    return RouteDecision(
        primary=primary,
        confidence=confidence,
        secondary=secondary,
        rationale=(
            f"[mock_router] Aggregated lexical evidence over {len(_corpus())} labelled "
            f"training rows selected {primary} (top-{_TOP_K} sum {best_score:.3f} vs "
            f"{next_agent} {next_score:.3f}). No model was called."
        ),
    )


route = classify
