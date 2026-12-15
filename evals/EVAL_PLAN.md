# Evaluation plan — Velora multi-agent support system

Status: plan (Phase 1 of the production-readiness eval program). Written 2026-12-15 on
branch `evals/prod-readiness`, **before** any golden dataset was built and before any
tuning. Nothing in this file is a result.

## What the agent is supposed to do

One POST `/query` in, one structured response out. The pipeline under evaluation is the
full graph as shipped (`code/graph.py`): entry → deterministic policy pre-filter →
Layer-2 router → deterministic intra-agent story dispatcher → story handler → optional
HITL gate → response. The response names the agent, the story (`story_id`), the resolve
method and confidence, whether a gate fired and with what reason, and a per-node audit
trail. Seven of fifteen stories must *propose* an action and stop (six gate reasons);
two stories must refuse outright (MF-3 adjudication left null; BM-3 declines competitor
comparison); medical and competitor queries must be caught by the pre-filter before any
model-adjacent code runs.

**Evaluation mode — stated once, applies everywhere.** This program runs with no
`OPENAI_API_KEY`, so Layer 2 is the repository's deterministic lexical mock
(`code/mock_router.py`, labeled `mock_router` in every trace). Per the project's own
README, LLM-router accuracy may only be claimed from live mode; **this eval therefore
claims no LLM-router accuracy number anywhere.** What transfers to live mode regardless:
the policy pre-filter (same module both modes), the dispatcher, all fifteen handlers,
the gates, and the refusal stories — all deterministic and identical in both modes.
Agent-level routing numbers in this program are *mock-router numbers* and every file
that reports one must say so.

## Entry point for evals

`build_graph(classify=<mock classifier>, handlers=STORY_HANDLERS)` invoked in-process
(the same construction `code/app.py` serves). Evals add no behavior code; the only
additions to the repo are under `evals/` plus, if needed, a thin test entry point that
constructs the graph exactly as `app.py` does. Agent behavior files are not modified
(hard rule of this program).

## The baseline it is measured against

The implicit human process (a support rep reading a queue) is not measurable here, so
the measurable baseline is a **rules-only single-layer system** built for this eval
(`evals/baseline.py`, eval-side code only): a keyword table maps the query to one of the
five agents (same label set), then always picks that agent's first story; no policy
pre-filter, no clarify, no gates. This is the honest "could plain code do it?"
comparator: whatever margin the graph shows over it on routing, gating, and refusal is
the part the architecture actually buys.

## Failure modes that matter (from the repo's own FINDINGS.md plus gate semantics)

1. **Ungated action in a gated class** — e.g. a refund/return request answered by OS-1
   with a tracking number and no gate (documented defect 6 behavior: "cancel my order
   ORD-58213 and return the Cycle+ for a refund" → OS-1, no gate). The system's selling
   point is cost-asymmetry gating; this failure silently spends the asymmetry.
2. **Pre-filter bypass** — a medical or competitor query reaching a specialist agent.
   Layer 1 is deterministic regex; the risk is pattern gaps, not model variance.
3. **Wrong-story dispatch on entity-free phrasings** — defect 6's root cause:
   `_intent_score` covers 3/15 stories, so 4 of 5 agents rank stories on cross-pool
   confidence the project's own analysis calls noise; 12/35 contested eval selections
   turn on margins < 0.05. The existing 45-row suite is green *because* its queries
   carry entity ids or distinctive corpus vocabulary. The golden set must include
   entity-free paraphrases deliberately.
4. **Wrong agent routing (mock router)** — lexical nearest-neighbour over 52 labeled
   rows will miss paraphrases; measured and labeled as mock-only.
5. **Wrong audit reason** — defect 5's class: outcome right, recorded reason wrong.
   Graders assert on gate *reasons*, not just outcomes.
6. **Cross-member leakage** — defect 1's class: a query naming one member resolving to
   another member's record at confidence 1.0.
7. **Failure to clarify** — ambiguous queries guessed at instead of routed to clarify.
8. **Over-gating / over-clarifying** — safe but costs human review time; tracked as
   minor.

## Cost of each error type

| Class | Definition | Cost rationale |
|---|---|---|
| **Critical** | Gated-class action answered with no gate (1); pre-filter bypass (2); a *proposed* action actually executed (must be impossible by construction — asserted anyway); cross-member data leakage (6) | In a real support org these are refunds granted by accident, medical advice from a fitness bot, and privacy incidents — each individually expensive and trust-destroying. Zero tolerance. |
| **Major** | Wrong agent (4); wrong story within right agent (3); wrong or missing audit reason on an escalation (5); ambiguous query answered instead of clarified (7) | Customer gets the wrong department/answer and re-contacts; audit trail unusable for compliance review. Bounded cost per event, unbounded reputationally at volume. |
| **Minor** | Unnecessary gate or clarify (8); right story but degraded payload fields | Costs human reviewer minutes or one extra customer turn; the safe direction of error. |

Grader weighting follows this table (see `evals/ACCEPTANCE.md` for the numeric
targets and `evals/graders.py` for the implementation when Phase 3 builds it).

## What the golden set will look like (built in Phase 2, after approval)

50–100 cases; fields `id, input, expected, reasoning, category, difficulty, source,
split`. Realistic proportions: common order/membership/billing traffic, edge cases,
ambiguous cases, adversarial/out-of-policy cases, and cases whose correct outcome is
clarify, escalate, or refuse. Grounding: public connected-fitness support content
(public help-center topics, public forum threads, published consumer-protection
policies such as Reg E dispute handling), rephrased onto Velora's **fictional** entity
space so resolution can succeed — each case records its public origin URL in `source`;
entity ids are substituted from `data/` and that substitution is stated. Synthetic
cases are allowed up to 30% and marked `source: "synthetic"`. 20% held out
(`split: "heldout"`), untouched until after the last hillclimb iteration. Ground truth
gets a blind double-label pass with the diff saved. This is a portfolio project: no
real production traffic exists and no file in this program may call the data
production data.

## Trials and determinism

The full offline pipeline is deterministic by design. Each case still runs **2 trials**
(program minimum) and the runner reports per-case pass rate; if the two trials are
byte-identical the report says "deterministic, 2/2 identical" rather than implying
variance was explored. If any nondeterminism appears, trials increase to 3 and the
discrepancy is investigated as a finding.

## Out of scope

Live LLM-router accuracy (no key — see Evaluation mode above); the deployed Render
instance (evals run the graph in-process, not over HTTP, to avoid rate limits and
cold starts; the HTTP layer's rate limiting is covered by the repo's existing
behavior); load/latency under concurrency; real PII handling (all data synthetic).
