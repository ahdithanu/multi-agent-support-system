# CLAUDE.md

Context file for Claude Code. Read this before touching anything in this repo.

---

## What this is

MSDS 442 (AI Agent Design and Development, Northwestern SPS) Final Project **Phase 1:
Requirements Analysis**. Instructor: Atef Bader, PhD. Worth 50 of 1000 course points.

The case study: design a multi-agent system that automates Velora's customer and
employee-facing services using LangChain/LangGraph and OpenAI models.

Phase 1 is analysis only. Phase 2 (Design, 100 pts) and Phase 3 (Implementation, 150 pts)
build directly on the artifacts produced here. **Every schema written in this phase is a
production commitment for Phase 3.** Optimize for that, not for the 50 points.

---

## The architecture under analysis

A supervisor/router pattern. One Router AI Agent receives all user input, classifies
intent, and dispatches to one of five specialist agents. A human-in-the-loop node sits
alongside the router.

```
User <-> Router AI Agent --+--> A: Business/Marketing AI Agent
                           +--> B: Data Science AI Agent
   human-in-the-loop       +--> C: Membership/Fraud AI Agent
                           +--> D: Order/Shipping AI Agent
                           +--> E: Product Recommendation AI Agent
```

The five agents and their responsibilities are enumerated verbatim in
`docs/requirements/requirements_spec_extract.md`. 23 responsibility lines total.
Do not invent responsibilities. Every user story must map to a quoted line.

---

## The four requirements

| # | Ask | Deliverable |
|---|-----|-------------|
| 1 | Assess whether all listed responsibilities/workflows/features can be *fully* automated by multimodal LLM agents | Analysis.pdf section 1 |
| 2 | 3 user stories per agent (15 total), implementable and specific | Analysis.pdf section 2 |
| 3 | A design/implementation table per agent per user story | Analysis.pdf section 3 |
| 4 | Generate training and testing data for every agent and user story | `data/` |

Final submission: `Project_Phase_1_Uthayakumar.zip` containing `Analysis.pdf`, all code
snippets, and all training/testing data.

---

## Position decisions already made (do not relitigate)

These were reasoned through before the repo existed. Implement them; don't re-derive them.

### Requirement 1 answer shape

**No, not fully.** Three-tier classification across all 23 responsibilities:

- **Tier 1 - Fully automatable.** Deterministic lookup/generation over known data.
  RAG plus tool-calling. Order status, tracking, shipping options and costs, product
  feature and compatibility Q&A, personalized recommendations, campaign metric
  retrieval, fitness data summarization, membership tier and benefits info, password
  reset initiation.
- **Tier 2 - Automatable with HITL gating.** Agent drafts or proposes; human approves.
  Gate on **cost asymmetry, not model confidence**. Refunds above a dollar threshold,
  warranty exceptions, account lockdown on suspected fraud, inventory and fulfillment
  decisions, customer-facing content that goes live, cross-sell strategy pushed to a
  sales team.
- **Tier 3 - Should not be fully automated regardless of capability.** Final chargeback
  adjudication and dispute outcomes (Reg E / card network liability). Direct handling of
  payment credentials (PCI DSS scope: the agent orchestrates the flow, never touches the
  PAN). Injury, cardiac, or pregnancy-adjacent fitness guidance (medical advice, real
  liability, Velora has product-recall history). Account termination. Competitor
  analysis (requires licensed third-party data the agent does not own and will otherwise
  hallucinate).

Then two **spec gaps**, which are the highest-signal content in the report:

1. The project overview lists *Performance Tracking* and *App Store Personalization* as
   automation targets, but the logical architecture diagram contains no agent for either.
   Either they fold into Data Science and Product Recommendation respectively, or the
   architecture is incomplete. Name it, propose the resolution.
2. The spec calls for *multimodal* agents, but only ~4 of the 23 responsibilities
   genuinely require non-text input: damaged-shipment photos, equipment setup/assembly
   photos, form-check video, error-screen screenshots. The other 20 are text plus
   structured data. Recommend scoping vision capability to those specific paths rather
   than all five agents. Vision calls cost more and add latency for zero benefit
   elsewhere.

### Requirement 2 rules

- All 15 stories in strict **"As a [role], I want [capability] so that [outcome]"** form.
  The instructor's own examples are inconsistent (two are raw questions). Be consistent
  anyway; it costs nothing and reads better.
- Every story must be **testable**: a pass/fail assertion must be writable against it.
- Every story quotes the specific responsibility line it maps to.
- Roles must vary. Not all 15 are "as a member." Use member, marketing specialist, data
  analyst, support agent, fulfillment coordinator, trust and safety analyst, etc. The
  spec explicitly serves both customers and employees.

### Requirement 3 table columns

One table per agent. Fixed column set, no deviation, because these are exactly the fields
Phase 2 needs:

`Story ID | Responsibility mapped | Input modality | Trigger/routing intent | Tools & APIs
called | Retrieval source | Prompt strategy | State keys read/written | Output schema |
HITL gate (Y/N + threshold) | Test assertion`

Story IDs: `BM-1..3`, `DS-1..3`, `MF-1..3`, `OS-1..3`, `PR-1..3`.

Prompt strategy is one of: `ReAct`, `structured-output`, `CoT`, `RAG-QA`,
`ReAct + structured-output`.

### Requirement 4 data layers

Record content is authored externally in ChatGPT per assignment requirement. This repo
does not generate record text.

Three layers, not one:

1. **Knowledge corpus** per agent, for retrieval. 30-50 records each, not 5. Retrieval
   must be non-trivial or the RAG is theater.
2. **Routing training set.** Labeled query -> agent pairs. The router is the single point
   of failure in this architecture, and it is the layer everyone else forgets. Include
   deliberately **ambiguous multi-intent queries** (e.g. "my bike arrived damaged and I
   want my money back" hits both Order/Shipping and Membership/Fraud) so multi-intent
   handling is demonstrable.
3. **Eval set** per agent. One row per test assertion from the Requirement 3 tables.
   Fields: input, expected agent, expected tool call, expected output shape, pass criteria.

---

## Conventions

- **Python 3.10+.** Type hints everywhere. `TypedDict` for graph state, `dataclass` for
  agent contracts.
- **No em dashes in any generated prose.** Use commas, colons, or sentence breaks.
- All data files are JSON, UTF-8, 2-space indent.
- Synthetic data must be internally consistent: an order ID referenced in an eval row must
  exist in that agent's corpus. Cross-file referential integrity is checked by
  `code/validate_data.py`.
- Code files in this phase are **stubs with docstrings and type signatures**. The
  requirement states complete implementation is not required. Do not write working agent
  logic tonight. Do write the schemas and contracts as if they were final, because they are.
- Deterministic generation. Seed every RNG with `442`.

## Voice

Analysis.pdf: formal academic register, tight sentences, no filler, no motivational
language, no restating the prompt back. Assertions with reasoning, not hedging.

README.md: direct, plain, first person. This one is a portfolio artifact.

---

## Build order

1. `docs/requirements/requirements_spec_extract.md` - responsibility lines, verbatim, numbered
2. `code/state_schema.py` - graph state (load-bearing for Phase 2/3)
3. `code/agent_contracts.py` - the five agents as data
4. Requirement 1 -> `docs/analysis/01_automation_assessment.md`
5. Requirement 2 -> `docs/analysis/02_user_stories.md`
6. Requirement 3 -> `docs/analysis/03_design_tables.md`
7. Ingest ChatGPT-authored data into `data/**` via `code/ingest_synthetic_data.py`
   (normalize, assign IDs, enforce schema). Do not author record content here.
8. `code/validate_data.py` - referential integrity check
9. Assemble `Analysis.pdf`, zip

## Scope discipline

Phase 1 is due tonight. Do not build working agents. Do not build a UI. Do not add agents
beyond the five in the spec. Ship to spec, then stop. Do not write synthetic record
content. If data is missing, say so and stop.

## Tool provenance

Requirements 1-3 (the analysis prose and tables) and all schema code (`state_schema.py`,
`agent_contracts.py`, `ingest_synthetic_data.py`, `validate_data.py`) were produced with
Claude Code. Requirement 4 data content (corpus records, routing examples, eval rows) was
authored with ChatGPT and ingested here. This provenance feeds the AI Tool Usage citation
in `Analysis.pdf`.


---

# PHASE 2 (supersedes all Phase 1 scope constraints above)

Phase 1 is submitted. The Phase 1 instruction not to write working agent
logic NO LONGER APPLIES. Phase 2 requires a working prototype.

Requirements:
1. Data listing for everything used in design and prototyping
2. LangGraph graph of the logical architecture, rendered with Mermaid
3. Instrumented code for ALL FIVE agents in the notebook
4. Working prototype implementing ONE user story per agent

Scope decision for tonight: implement OS-1, MF-1, BM-1 as working
stories. data_science and product_recommendation are nodes in the graph
with declared contracts but return a structured not-implemented response.
State this explicitly in the notebook.

Data on disk: data/{router,order_shipping,membership_fraud,
business_marketing}/. Tools read the `record` object keyed by `entities`.
Retrieval runs over `content`. Router policy paths (medical escalation,
competitor decline, clarify) are in data/router/routing_policy.json.

Guard against silent LangGraph failures: assert every state channel is
declared, call build_graph() rather than reusing a stale compile.
