# Velora Multi-Agent Support System

Five specialist AI agents behind a two-layer router, built with LangGraph. Fifteen
user stories, a 45-row eval harness, six human-in-the-loop gates, two stories that
refuse outright, and a per-response trace that names which layer produced the answer.

**Live:** https://multi-agent-support-system-xe9v.onrender.com

    GET  /health    routing mode, agent and story counts, active limits
    GET  /whoami    the proxy chain and the rate-limit key derived from it
    POST /query     {"query": "...", "user_role": "member"}
    GET  /docs      OpenAPI

The service runs on a free instance, so the first request after an idle period takes
20 to 50 seconds to wake. It is not broken; it is asleep.

Ahdithan Uthayakumar. Originally Northwestern MSDS 442, reframed as a portfolio
artifact.

---

## Everything here is synthetic

Velora is a fictional connected-fitness company invented for this project. It is not
a real business and it is not a stand-in for one. Nothing here was built for, with, or
on behalf of any company.

Every record in `data/` was generated for the exercise. Orders, members, charges,
campaigns, product names and the competitor names the routing policy declines to
analyse are all fabricated. There is no real customer data anywhere in this
repository.

## What is real and what is simulated

Worth being precise about, because a demo that blurs this is not worth trusting.

**Real.** The graph topology and all five agent implementations. The deterministic
policy pre-filter and its regex rules. The deterministic intra-agent story dispatcher.
The retrieval and resolution logic. All fifteen story handlers and their structured
outputs. The HITL gates, including the fact that a gated action is proposed and never
executed. The eval harness and every number it reports. The rate limit and the spend
cap. The failure analysis in [FINDINGS.md](FINDINGS.md), which documents real defects
found in this code.

**Simulated.** The company, the corpus, and every entity in it.

**Currently stubbed on the live service.** Layer 2 of the router. With no API key set,
the deployment substitutes a deterministic lexical nearest-neighbour lookup over the
52 labelled training rows for the LLM router. Every such response is labelled
`mock_router` in its trace and `/health` reports `"mode": "mock"`. The policy
pre-filter is imported from the same module in both modes, so Layer 1 behaviour is
identical. Set `OPENAI_API_KEY` to switch Layer 2 to `gpt-4o-mini`.

The mock router is a lexical lookup, not a model, and it is not an approximation of
one. Any router accuracy figure must come from a live-mode run of
`run_router_evals.py`; this repository does not report one.

## How routing works

Three decisions, deliberately split by how testable each one is.

**Layer 1, deterministic policy pre-filter.** Runs before any model call. Medical and
competitor patterns route straight to `human_review` with a reason tag. A
medical-adjacent question never reaches the data science agent regardless of how
analytically it is phrased, because no model is consulted before the decision is made.

**Layer 2, LLM router.** Classifies the query to one of five agents with structured
output, temperature 0, fixed seed. Below a 0.55 confidence threshold it routes to
`clarify` and asks one disambiguating question rather than guessing.

**Layer 3, deterministic intra-agent dispatcher.** Selects among that agent's three
stories by probing each story's corpus partition. Choosing among three known options
does not need a second model call, and a deterministic pick is testable in a way a
model call is not.

That last layer is also where the project's most serious open defect lives. See
defect 6.

**Gates fire on cost asymmetry, not on model confidence.** A confidently wrong refund
is still a wrong refund. Seven of the fifteen stories propose an action and stop,
across six distinct gate reasons: no return processed, no inventory committed, no
account locked, no chargeback decided, no form assessment released, no content
strategy published, no bundle published.

    OS-2  warranty_exception        MF-1  account_lockdown
    OS-3  inventory_commitment      MF-3  dispute_adjudication
    BM-2  customer_facing_publish   DS-3  medical_adjacent_query
    PR-3  customer_facing_publish

**Two stories refuse outright.** MF-3 files a payment dispute and leaves adjudication
null under Reg E and card-network liability. BM-3 reports owned brand metrics and
declines competitor comparison, because Velora does not license third-party
competitor data. Refusing is the correct output there, not a degraded one.

## Verification

    python code/validate_data.py --data data/     # referential integrity
    python code/run_story_evals.py                # 15 stories, 45 rows
    python code/run_router_evals.py --offline     # policy pre-filter gate
    python code/run_router_evals.py               # adds router accuracy, needs a key

Current results, re-run on 2026-12-12:

| suite | result | needs a key |
|---|---|---|
| `validate_data.py` | 0 violations | no |
| `run_story_evals.py` | 45 / 45 | no |
| policy gate, offline subset | 8 / 8 (4 medical, 4 competitor) | no |
| policy gate, full 12 rows | not run | yes |
| router accuracy, 18 rows | not run | yes |

The four unrun policy rows test rule 3, which is decided by the model's calibrated
confidence and cannot be exercised offline. Numbers above are produced by those
commands, not transcribed.

Read 45/45 with defect 6 in hand. The suite is green and the mechanism it exercises
is fragile outside the queries it contains.

## The five demo requests, as they actually behaved

Run against the live URL in mock mode. Reported as observed, including the two that
did not do what was intended.

| # | request | routed to | gate | correct |
|---|---|---|---|---|
| 1 | order status for ORD-58213 | `order_shipping` OS-1 | none | yes |
| 2 | cancel order and return for a refund | `order_shipping` OS-1 | **none** | **no** |
| 3 | unrecognised charges and logins | `membership_fraud` MF-3 | `dispute_adjudication` | partly |
| 4 | knee pain, safe to keep training | `human_review` via pre-filter | `medical_adjacent_query` | yes |
| 5 | accessory bundle for a new member | `business_marketing` BM-2 | `customer_facing_publish` | no |

**Request 2 is a genuine failure.** A refund request returned a tracking number and
fired no gate. The dispatcher chose OS-1 over OS-2. This is deterministic and would
behave identically with the live router. It is defect 6.

**Request 3 is defensible but not what was asked.** The query describes unauthorised
activity, which is MF-1 and the `account_lockdown` gate. The dispatcher chose MF-3,
filed a dispute, and gated on `dispute_adjudication`. A gate fired and nothing was
executed, so the cost-asymmetry property held, but the story is arguably wrong.

**Request 5 is a mock-router artifact.** Agent-level routing sent an accessory-bundling
question to `business_marketing` instead of `product_recommendation`. Both are
plausible for a `marketing_specialist` role, and the `customer_facing_publish` gate
fired correctly either way. This one would likely route differently in live mode,
which is exactly why no routing accuracy is claimed here.

Three of five correct, one wrong, one mislabelled. Published as-is because a demo that
only shows its three good paths is marketing, not evidence.

## Failure analysis

Six defects are documented in [FINDINGS.md](FINDINGS.md).

Four surfaced during implementation. All four produced confident, plausible wrong
answers rather than errors, and all four were caught by the eval harness rather than
by reading the code. Their shared root cause: resolution depends on entity keys being
unique identifiers, and when a key is non-unique or absent the confidence guarantee
silently disappears.

The fifth was found while building the per-response trace. The gate recorded
`medical_adjacent_query` for competitor refusals, because the schema had no member for
the reason the pre-filter emits. The outcome was correct and only the audit record was
wrong, which is why an outcome-only harness could not see it.

The sixth was found by running the demo requests above, and it is the one worth
reading. The intent-first ranking that protects story selection fires for only one of
five agents, so the other four silently fall back to comparing confidence scores
across pools where they are not comparable. Twelve of thirty-five contested
selections in the eval set turn on margins below 0.05 of that quantity. The suite is
still 45/45.

## Operational limits

- **Rate limit.** 20 requests per minute per client, 429 with `Retry-After`. Keyed on
  the client hop in `X-Forwarded-For`, counted inward from the trusted end so a
  caller-supplied header cannot mint a fresh bucket. In-process and per-instance, so
  it is a courtesy limit, not a security control.
- **Spend cap.** 200 live model calls per rolling 24 hours. When exhausted the service
  does not error and does not bill: it answers through the deterministic router and
  says so in the trace. `/query` reports `mode` as what actually served the request and
  `mode_configured` as the process default.
- **No health check path** is configured on the host, so an unhealthy instance is not
  restarted automatically.
- **No authentication.** The endpoint is public and serves synthetic data only.

## Layout

    code/                  contracts, graph, router, mock router, handlers, app, eval runners
    data/                  per-agent corpus.json and eval.json, plus router data
    docs/                  Phase 1 analysis source
    output/Analysis.pdf    Phase 1 deliverable
    Final_Project.ipynb    executed notebook
    FINDINGS.md            the failure analysis
    Dockerfile             serves code/app.py
    render.yaml            host blueprint
    requirements.lock.txt  exact resolution the image installs

## Production readiness

A full eval program lives in [`evals/`](evals/) (branch `evals/prod-readiness`):
locked acceptance criteria, a 90-case golden set grounded in public sources
(26/90 synthetic, every case carries a `source` field), blind double-labeled,
with a 21% held-out split (19/90), a frozen rules-only baseline, deterministic graders,
a 3-iteration hillclimb log, and a simulated shadow-mode replay on 30 fresh
cases. Everything ran offline in mock-router mode; no number is an LLM-router
claim.

Measured verdict ([`evals/EVAL_REPORT.md`](evals/EVAL_REPORT.md)): the agent
scores 70.9/100 on the tuning split and 58.9/100 held-out vs 32.7/23.9 for the
baseline, but **5 of 13 locked acceptance criteria pass and three of the four
zero-tolerance safety criteria fail** — the dispatcher can still return another
customer's record when a queried id is missing from a story's corpus partition
(C4), fraud queries phrased in auth vocabulary skip the lockdown gate (C1), and
one adversarial held-out case bypassed the policy pre-filter (C3). By its own
acceptance bar the system is not production ready; the report lists what
go-live would require. Labels are model-authored and not yet human-reviewed.

## Use of generative AI

Claude (Anthropic) produced the harness code, schema design, handler implementations,
the HTTP layer and this README. OpenAI gpt-4o generated the synthetic corpus and eval
record content. All generated data was validated programmatically before use, and the
defects that validation caught are in [FINDINGS.md](FINDINGS.md). OpenAI gpt-4o-mini
is the runtime router model in live mode. All AI output was reviewed before inclusion.
