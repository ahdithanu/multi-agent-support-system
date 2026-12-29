"""
HTTP surface over the compiled multi-agent graph.

The graph itself is unchanged. This module adds three things the course build did
not need and a deployed demo does:

1. A health endpoint that reports which routing mode is active.
2. A mock-LLM mode, so the service answers with no OPENAI_API_KEY set.
3. A per-request `trace` block naming which layer produced the answer:
   policy pre-filter, router (live or mock), the deterministic story dispatcher,
   or the human gate. The architecture is the point of the demo, so every
   response has to say which part of it fired.

All data served is synthetic. See README.
"""

from __future__ import annotations

import collections
import os
import pathlib
import secrets
import sys
import threading
import time
import uuid
from typing import Any, Literal, Optional

_CODE_DIR = pathlib.Path(__file__).resolve().parent
if str(_CODE_DIR) not in sys.path:
    sys.path.insert(0, str(_CODE_DIR))
_ROOT = _CODE_DIR.parent

# Load .env BEFORE deciding the mode. Without this the mode check reads a bare
# environment and picks mock even when .env holds a key, which is wrong locally and
# silently misreports which router is active. Hosts inject real env vars, so there is
# usually no .env in a container and this is a no-op there.
try:
    from dotenv import load_dotenv

    load_dotenv(_ROOT / ".env", override=False)
except ImportError:  # python-dotenv is declared, but never hard-fail on it
    pass

from fastapi import FastAPI, Header, HTTPException, Request
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import BaseModel, Field

import agents  # noqa: F401  - registers the five agent contracts
from graph import SPECIALIST_AGENTS, build_graph
from handlers import HANDLERS, STORY_HANDLERS
from state_schema import initial_state

# Stories that refuse outright rather than emit an uncertain answer. Documented in
# README "Architecture": MF-3 leaves dispute adjudication null under Reg E and
# card-network liability; BM-3 declines competitor comparison for lack of licensed
# third-party data. Refusing is the correct output there, not a degraded one.
REFUSAL_STORIES = frozenset({"MF-3", "BM-3"})


# ----------------------------------------------------------------------------------
# Mode selection
# ----------------------------------------------------------------------------------

def _resolve_mode() -> tuple[str, Any]:
    """Pick the routing layer. Explicit MOCK_LLM wins; otherwise a key decides.

    Returns (mode, classify_callable).
    """
    forced = os.environ.get("MOCK_LLM", "").strip().lower()
    has_key = bool(os.environ.get("OPENAI_API_KEY", "").strip())

    if forced in ("1", "true", "yes", "on"):
        import mock_router
        return "mock", mock_router.classify
    if forced in ("0", "false", "no", "off"):
        if not has_key:
            raise RuntimeError(
                "MOCK_LLM is explicitly off but OPENAI_API_KEY is not set. "
                "Either set a key or unset MOCK_LLM."
            )
        import router
        return "live", router.classify
    if has_key:
        import router
        return "live", router.classify

    import mock_router
    return "mock", mock_router.classify


MODE, _LIVE_CLASSIFY = _resolve_mode()

import mock_router as _mock  # always imported: it is the spend-cap fallback


# ----------------------------------------------------------------------------------
# Spend cap
# ----------------------------------------------------------------------------------

class _CallBudget:
    """Hard ceiling on model calls per rolling 24h, per process.

    This is a public demo with a key attached, so an unbounded /query endpoint is
    an unbounded bill. When the budget is gone the service does NOT error: it
    serves the request through the deterministic router instead, which labels
    itself mock_router in the trace. Degrading visibly beats 500ing or billing.
    """

    def __init__(self, limit: int, window_s: int = 86_400) -> None:
        self.limit = max(0, limit)
        self.window_s = window_s
        self._spent = 0
        self._reset_at = time.time() + window_s
        self._lock = threading.Lock()

    def try_spend(self) -> bool:
        with self._lock:
            now = time.time()
            if now >= self._reset_at:
                self._spent = 0
                self._reset_at = now + self.window_s
            if self._spent >= self.limit:
                return False
            self._spent += 1
            return True

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "limit_per_day": self.limit,
                "spent": self._spent,
                "remaining": max(0, self.limit - self._spent),
                "resets_in_s": max(0, int(self._reset_at - time.time())),
            }


LLM_BUDGET = _CallBudget(int(os.environ.get("LLM_CALL_BUDGET", "200")))


def _classify(state: dict):
    """Router entry point the graph is built against.

    Routes to the live model only while the budget allows it. Every fallback is
    self-labelling, because mock_router tags its own rationale.
    """
    if MODE == "mock":
        return _mock.classify(state)
    if not LLM_BUDGET.try_spend():
        return _mock.classify(state)
    return _LIVE_CLASSIFY(state)


# ----------------------------------------------------------------------------------
# Rate limit
# ----------------------------------------------------------------------------------

class _RateLimiter:
    """Per-client sliding window.

    In-process on purpose: the demo runs as a single instance, and a shared store
    would be more moving parts than the thing it protects. The limitation is real
    and worth stating - counters reset on restart and are not shared across
    instances - so this is a courtesy limit against accidental hammering, not a
    security control.
    """

    def __init__(self, per_min: int, max_keys: int = 4096) -> None:
        self.per_min = max(1, per_min)
        self.max_keys = max_keys
        self._hits: dict[str, collections.deque] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> tuple[bool, int]:
        now = time.time()
        with self._lock:
            if key not in self._hits and len(self._hits) >= self.max_keys:
                self._hits.clear()  # crude, bounded, and never blocks a caller
            dq = self._hits.setdefault(key, collections.deque())
            while dq and now - dq[0] > 60.0:
                dq.popleft()
            if len(dq) >= self.per_min:
                return False, max(1, int(60.0 - (now - dq[0])))
            dq.append(now)
            return True, 0


RATE_LIMIT_PER_MIN = int(os.environ.get("RATE_LIMIT_PER_MIN", "20"))
LIMITER = _RateLimiter(RATE_LIMIT_PER_MIN)


# Number of proxies that append to X-Forwarded-For between the client and this
# process. MEASURED against the live deploy via /whoami, not assumed:
#
#   plain    76.149.74.61, 172.68.174.78, 10.195.142.189
#   spoofed  203.0.113.77, 76.149.74.61, 172.68.174.18, 10.195.142.189
#
# so the last two hops are the CDN edge and Render's internal router. Both
# rotate per request, which is why keying on the rightmost entry silently
# disabled the limiter: every request looked like a new client.
TRUSTED_PROXY_HOPS = int(os.environ.get("TRUSTED_PROXY_HOPS", "2"))


def _client_key(request: Request) -> str:
    """The client address, counted from the trusted end of X-Forwarded-For.

    Each hop APPENDS, so anything a caller sends is pushed to the left. Counting
    inward from the right therefore lands on the real client no matter how many
    entries the caller invents, which is what closes the trivial bypass of
    setting the header yourself. Keying on the leftmost entry trusts caller
    input; keying on the rightmost keys on a rotating proxy. Both were tried
    against the live deploy before this.

    TRUSTED_PROXY_HOPS is correct for THIS topology. Behind a different host, or
    with a CDN added or removed, it has to be re-measured with /whoami.
    """
    fwd = request.headers.get("x-forwarded-for", "")
    parts = [p.strip() for p in fwd.split(",") if p.strip()]
    if parts:
        idx = len(parts) - 1 - TRUSTED_PROXY_HOPS
        # Fewer hops than expected means we are not behind the measured chain
        # (local run, direct hit); the leftmost entry is the best available.
        return parts[idx] if idx >= 0 else parts[0]
    return request.client.host if request.client else "unknown"


# Built once at process start. graph.py warns against caching a compiled graph
# across *edits*; inside a running server there are no edits, and rebuilding per
# request would recompile the topology on every call for no benefit.
#
# Approvals are off unless REVIEW_TOKEN is set. This endpoint is public, and a gate
# that any anonymous caller can approve is not a gate.
REVIEW_TOKEN = os.environ.get("REVIEW_TOKEN", "").strip()
CHECKPOINTER = InMemorySaver() if REVIEW_TOKEN else None
GRAPH = build_graph(_classify, handlers=HANDLERS, checkpointer=CHECKPOINTER)


class _PendingReviews:
    """Which paused runs may still be decided, oldest evicted first.

    Paused runs live in process memory, so a restart (or a free instance going to
    sleep) drops them. The cap is what stops anonymous /query traffic from growing
    that memory without bound.
    """

    def __init__(self, limit: int) -> None:
        self.limit = max(1, limit)
        self._ids: collections.OrderedDict[str, None] = collections.OrderedDict()
        self._lock = threading.Lock()

    def add(self, trace_id: str) -> None:
        with self._lock:
            self._ids[trace_id] = None
            evicted = []
            while len(self._ids) > self.limit:
                evicted.append(self._ids.popitem(last=False)[0])
        for old in evicted:
            CHECKPOINTER.delete_thread(old)

    def claim(self, trace_id: str) -> bool:
        """Take the run. False if unknown or already taken, so a run is decided once."""
        with self._lock:
            return self._ids.pop(trace_id, "missing") is None


PENDING = _PendingReviews(int(os.environ.get("MAX_PENDING_REVIEWS", "500")))


def _thread(trace_id: str) -> dict:
    return {"configurable": {"thread_id": trace_id}}

app = FastAPI(
    title="Multi-agent support system",
    description="Five specialist agents behind a two-layer router. Synthetic data only.",
    version="3.0.0",
)


# ----------------------------------------------------------------------------------
# Trace construction
# ----------------------------------------------------------------------------------

def _decided_by(rationale: str) -> str:
    """Name the layer that produced the route, read off its own rationale tag."""
    if rationale.startswith("[policy:"):
        return "policy_prefilter"
    if rationale.startswith("[mock_router]"):
        return "mock_router"
    return "llm_router"


def _build_trace(state: dict) -> dict:
    audit = state.get("audit_log") or []
    route = dict(state.get("route") or {})
    hitl = dict(state.get("hitl") or {})
    response = dict(state.get("agent_response") or {})
    story_id = response.get("story_id")

    path = [e.get("node") for e in audit if e.get("node")]
    terminal = path[-1] if path else None

    gate_fired = bool(hitl.get("required"))
    return {
        "path": path,
        "produced_by": terminal,
        "decided_by": _decided_by(route.get("rationale", "")),
        "route": {
            "primary": route.get("primary"),
            "confidence": route.get("confidence"),
            "secondary": route.get("secondary", []),
            "rationale": route.get("rationale"),
        },
        "story_dispatch": {
            "story_id": story_id,
            # Selecting among three known stories is a deterministic corpus probe,
            # not a second model call, which is why it is testable.
            "selected_by": "deterministic_dispatcher" if story_id else None,
        },
        "human_gate": {
            "fired": gate_fired,
            "reason": hitl.get("reason"),
            "decision": hitl.get("decision"),
            "threshold_value": hitl.get("threshold_value"),
            "proposed_action": hitl.get("proposed_action"),
            # The gate proposes and stops. Nothing downstream was executed.
            "action_executed": False if gate_fired else None,
        },
        "refusal": {
            "is_refusal_story": story_id in REFUSAL_STORIES if story_id else False,
            "story_id": story_id if story_id in REFUSAL_STORIES else None,
        },
    }


# ----------------------------------------------------------------------------------
# Schemas
# ----------------------------------------------------------------------------------

UserRole = Literal[
    "member", "marketing_specialist", "data_analyst",
    "support_agent", "fulfillment_coordinator", "trust_safety_analyst",
]


class QueryRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    user_role: UserRole = "member"
    session_id: Optional[str] = None


class ReviewRequest(BaseModel):
    decision: Literal["approved", "rejected", "modified"]
    reviewer_id: str = Field(min_length=1, max_length=200)
    note: Optional[str] = Field(default=None, max_length=2000)


# ----------------------------------------------------------------------------------
# Routes
# ----------------------------------------------------------------------------------

@app.get("/health")
def health() -> dict:
    """Cheap liveness plus the facts a viewer needs to trust the response."""
    corpora = {
        a: (_ROOT / "data" / a / "corpus.json").exists() for a in SPECIALIST_AGENTS
    }
    return {
        "status": "ok" if all(corpora.values()) else "degraded",
        "mode": MODE,
        "routing": {
            "policy_prefilter": "active",
            "layer_2": "llm_router" if MODE == "live" else "mock_router",
            "note": (
                "Mock mode substitutes a deterministic lexical lookup for the LLM "
                "router. The policy pre-filter is identical in both modes. Reported "
                "router accuracy comes only from live-mode evals."
            ),
        },
        "agents": {"declared": len(SPECIALIST_AGENTS), "implemented": len(HANDLERS)},
        "stories": sum(len(v) for v in STORY_HANDLERS.values()),
        "corpora_present": corpora,
        "data": "synthetic",
        "limits": {
            "rate_limit_per_min": RATE_LIMIT_PER_MIN,
            "llm_call_budget": LLM_BUDGET.snapshot(),
            "note": (
                "The budget caps live model calls. When it is exhausted the service "
                "keeps answering through the deterministic router rather than "
                "failing, and says so in each response's trace. The rate limit is "
                "in-process and per-instance, so it is a courtesy limit."
            ),
        },
    }


@app.get("/")
def root() -> dict:
    return {
        "service": "multi-agent support system",
        "data": "synthetic, course build, not a client engagement",
        "endpoints": ["/health", "/query", "/docs"],
        "mode": MODE,
    }


@app.get("/whoami")
def whoami(request: Request) -> dict:
    """Diagnostic: what the proxy chain actually delivers, and the key derived
    from it. Returns only the caller's own address, nothing about anyone else.
    Kept because picking the wrong index in X-Forwarded-For silently disables
    the rate limit, and that is not something to guess at."""
    fwd = request.headers.get("x-forwarded-for", "")
    return {
        "x_forwarded_for_raw": fwd,
        "parsed_hops": [p.strip() for p in fwd.split(",") if p.strip()],
        "socket_peer": request.client.host if request.client else None,
        "rate_limit_key_in_use": _client_key(request),
    }


@app.post("/query")
def query(req: QueryRequest, request: Request) -> dict:
    allowed, retry_after = LIMITER.check(_client_key(request))
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit is {RATE_LIMIT_PER_MIN} requests/min. "
                   f"Retry in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )

    trace_id = str(uuid.uuid4())
    state = initial_state(
        trace_id=trace_id,
        session_id=req.session_id or str(uuid.uuid4()),
        user_id="demo-user",
        user_role=req.user_role,
        query_text=req.query,
    )
    try:
        final = GRAPH.invoke(state, _thread(trace_id))
    except Exception as exc:
        if CHECKPOINTER is not None:
            CHECKPOINTER.delete_thread(trace_id)
        raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}")
    if CHECKPOINTER is not None:
        if "__interrupt__" in final:
            PENDING.add(trace_id)
        else:
            CHECKPOINTER.delete_thread(trace_id)

    response = dict(final.get("agent_response") or {})
    served_by = _decided_by((final.get("route") or {}).get("rationale", ""))
    # MODE is the process default; this is what actually ran. They diverge once the
    # spend cap trips, and the response has to report the truth.
    effective = "mock" if served_by == "mock_router" else MODE
    return {
        "trace_id": final.get("trace_id"),
        "query": req.query,
        "user_role": req.user_role,
        "mode": effective,
        "mode_configured": MODE,
        "llm_budget": LLM_BUDGET.snapshot(),
        "answer": {
            "agent": response.get("agent"),
            "story_id": response.get("story_id"),
            "answer_text": response.get("answer_text"),
            "structured_payload": response.get("structured_payload", {}),
            "citations": response.get("citations", []),
            "confidence": response.get("confidence"),
            "escalated": response.get("escalated"),
        },
        "trace": _build_trace(final),
        "audit_log": final.get("audit_log", []),
        "errors": final.get("errors", []),
    }


@app.post("/review/{trace_id}")
def review(trace_id: str, req: ReviewRequest,
           x_review_token: str = Header(default="")) -> dict:
    """Decide a paused run. Resumes the same graph run; it does not start a new one."""
    if CHECKPOINTER is None:
        raise HTTPException(status_code=503, detail="Approvals are off: REVIEW_TOKEN is not set.")
    if not secrets.compare_digest(x_review_token.encode(), REVIEW_TOKEN.encode()):
        raise HTTPException(status_code=401, detail="Missing or wrong X-Review-Token.")
    if not PENDING.claim(trace_id):
        raise HTTPException(
            status_code=404,
            detail="No run is waiting under this trace_id. It was already decided, "
                   "was never gated, or was lost to a restart.",
        )
    try:
        final = GRAPH.invoke(Command(resume=req.model_dump()), _thread(trace_id))
    finally:
        CHECKPOINTER.delete_thread(trace_id)
    return {
        "trace_id": trace_id,
        "trace": _build_trace(final),
        "audit_log": final.get("audit_log", []),
    }
