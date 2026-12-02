# Velora Multi-Agent Support System
MSDS 442 Final Project, Phase 3 (Implementation)
Ahdithan Uthayakumar

## Everything here is synthetic

Velora is a fictional connected-fitness company invented for this project. It is not
a real business, it is not a stand-in for one, and nothing here was built for or with
any company. Every record in `data/` was generated for the exercise: orders, members,
charges, campaigns and product names are all fabricated. There is no real customer
data anywhere in this repository, and the competitor names the routing policy declines
to analyse are invented too.

This is coursework (Northwestern MSDS 442) reframed as a portfolio artifact.

## What this is

Five specialist AI agents behind a router, built with LangGraph and OpenAI models.
Three user stories per agent, fifteen implemented end to end, each with a retrieval
corpus, executable eval assertions, and where the contract requires it, a
human-in-the-loop gate.

## Layout

    code/                 agent contracts, graph, router, handlers, eval runners
    data/                 per-agent corpus.json and eval.json, plus router data
    docs/                 Phase 1 analysis source
    Analysis.pdf          Phase 1 deliverable (Requirements 1-3)
    Final_Project.ipynb   executed notebook with saved outputs

## Verification

    python code/validate_data.py --data data/    # referential integrity, 0 violations
    python code/run_story_evals.py               # 45/45, no model calls
    python code/run_router_evals.py              # router accuracy, live model calls

`validate_data.py` and `run_story_evals.py` need no API key. The router evals and
the notebook's section 6b do.

## Architecture

Routing is two-layer. Deterministic policy pre-filters fire before any model call, so
a medical-adjacent query never reaches the data science agent regardless of how
analytically it is phrased. An LLM router then classifies to an agent. Inside the
agent, a deterministic dispatcher selects among its three stories by probing each
story's corpus partition. Selecting among three known options does not need a second
model call, and a deterministic pick is testable in a way a model call is not.

Gates fire on cost asymmetry, not on model confidence. A confidently wrong refund is
still a wrong refund. Six of the fifteen stories propose an action and stop: no return
is processed, no inventory committed, no account locked, no chargeback decided, no
form assessment released, no bundle published.

Two stories refuse outright. MF-3 files a payment dispute but leaves adjudication null
under Reg E and card-network liability. BM-3 reports owned brand metrics but declines
competitor comparison, stating that Velora does not license third-party competitor
data. Refusing is the correct output there, not a degraded one.

## Failure analysis

Four defects surfaced during implementation. All four produced confident wrong
answers rather than errors, and all four were caught by the eval harness rather than
by reading the code. The short version: resolution depends on entity keys being unique
identifiers, and when a key is non-unique or absent the confidence guarantee silently
disappears.

A fifth is documented alongside them. It was found later, while adding the per-response
trace, and the harness did not catch it because the harness asserts on outcomes and the
outcome was correct. Only the recorded reason for a refusal was wrong.

Root cause and fixes for all five: [FINDINGS.md](FINDINGS.md).

## Use of generative AI

Claude (Anthropic) produced the harness code, schema design, and handler
implementations. OpenAI gpt-4o generated synthetic corpus and eval record content via
the API. All generated data was validated programmatically before use; three defects
that validation caught are documented in the notebook. OpenAI gpt-4o-mini serves as
the runtime router model. All AI output was reviewed and edited before inclusion.
