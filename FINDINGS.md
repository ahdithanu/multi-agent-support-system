# Failure analysis

Seven defects are documented here.

Four surfaced during implementation. All four produced confident, plausible,
**wrong answers** rather than errors, and all four were caught by the eval harness
rather than by reading the code.

The fifth was found while building the HTTP trace layer, and the sixth by running
the demo requests against the deployed service. Neither was caught by the harness,
and the sixth explains why: the harness is green on a mechanism that is fragile
outside the queries it tests. The seventh was found by `run_trajectory_evals.py`,
the first suite here that runs the graph rather than calling handlers.

This file is the substance of the project. The architecture is ordinary; what is
worth reading is how the failures were found and why they were invisible.

All data is synthetic and the company is fictional. See the README.

---

Three defects surfaced during Phase 3. All three produced confident, plausible,
wrong answers rather than errors, and all three were caught by the eval harness
rather than by reading code. They share one root cause.

**Resolution depends on entity keys being unique identifiers.** `resolve()` tries
an exact entity-literal match first and falls back to lexical retrieval. The
entity match returns confidence 1.0. When the entity key is not unique, or when
the corpus carries no literal at all, that guarantee silently disappears.

**Defect 1 — non-unique entity key.** `cohort_id` was recorded as an entity on all
ten DS-1 records, but ten members share a cohort. `match_entity_literal` returns
the first record whose entity value appears in the query, so a query naming
member `MEM-40826` in cohort `COH-POWER-Q3` resolved to a different member's
record at confidence 1.0. Fixed by constraining entity keys to unique
identifiers; `cohort_id` remains in `content` for retrieval and in the payload,
but is no longer a lookup key.

**Defect 2 — confidence saturation.** The lexical branch computes
`confidence = 0.55 + 0.45 * margin`, where margin is 1 minus the ratio of the
runner-up score to the top score. When only one record in a candidate pool clears
the retrieval floor, the runner-up is 0, margin is 1.0, and confidence saturates
at exactly 1.0 — indistinguishable from an exact identifier match. `select_story`
compared stories on confidence alone, so a single-candidate lexical hit beat a
real entity match and PR-3 queries resolved to PR-2. Fixed by ranking on
`(entity_id_match, confidence)`, so an exact match always outranks a lexical one.

**Defect 3 — near-identical records.** The ten BM-3 brand-performance records
differ only by reporting period. A query for July resolved to the August 15–21
record at confidence 0.565. Fixed by lifting each record's human-readable period
phrase into `entities`, making the distinguishing value a lookup key.

**Consequence for story dispatch.** Business/Marketing exposed a fourth,
structural version of the same problem. Its corpus embeds no entity literals in
`content` at all, so all three BM stories resolve lexically, scores land between
0.55 and 0.86, and — critically — those scores are normalized *within* each
story's own candidate pool and are therefore not comparable across pools.
Ranking BM stories on retrieval confidence is noise. `select_story` now scores a
story's declared `routing_intent` vocabulary first and uses retrieval only to
break ties. Intent is comparable across stories; normalized retrieval confidence
is not.

The per-row confidence column in section 6a makes this visible: agents that
resolve on identifiers report 1.0, Business/Marketing reports 0.588 to 0.853.
That gap is a property of the corpus, not a defect.

**What this would change in a production build.** Entity-key uniqueness belongs in
a corpus validation step at ingest, asserted per story partition, rather than
discovered downstream by an eval failure. All three defects would have been
compile-time errors instead of silent wrong answers.

---

## Defect 5 - the gate recorded the wrong reason for its own refusal

Found while adding the per-response trace to the HTTP layer, not by the eval
harness, because nothing asserted on gate *reasons*.

`human_review_node` inferred the escalation reason for any router-originated
escalation, and defaulted to `medical_adjacent_query` whenever confidence was
adequate and no secondary intent existed. The policy pre-filter already names
its own reason, tagging the rationale `[policy:competitor_analysis_declined]`,
but the node threw that away.

The root cause sits one level deeper: `HITLReason` had no
`competitor_analysis_declined` member at all, so the reason the pre-filter emits
could not be represented in state. The schema could not hold the truth, so the
node substituted something it could.

Consequence: every competitor refusal was logged to the audit trail as a medical
escalation. The refusal itself was correct and the user-visible behaviour was
correct. Only the record of *why* was wrong, which is the worst kind of defect in
a system whose selling point is that a human can audit what it decided.

Fixed by adding the schema member and having the node read the
`[policy:<reason>]` tag, validated against the schema so an unknown tag can
never reach `HITLRequest`.

The lesson generalises past this bug: the eval harness asserted on *outcomes*
and the outcomes were right, so nothing failed. An assertion on the reason code
would have caught it immediately.

---

## Defect 6 - the harness is green while story selection is decided by luck

Found by running the five demo requests against the deployed service, which is what
that exercise is for. This is the most serious finding in the project and the eval
suite does not detect it.

**Symptom.** Two off-corpus phrasings of the same intent select different stories,
and one selects an employee-facing story for a customer request:

    "I want to return the Cycle+ for a refund"                      -> OS-2  correct
    "cancel my order ORD-58213 and return the Cycle+ for a refund"  -> OS-1  wrong
    "I want to cancel my order and get a refund"                    -> OS-3  wrong

OS-1 is order status, so the second query returns a tracking number to someone asking
for a refund and **fires no gate at all**. OS-3 is inventory fulfillment, an
employee-facing story, so the third routes a customer cancellation into warehouse
tooling. Neither is a mock-mode artifact: `select_story` is deterministic and runs
identically with the live router, because the router picks the *agent* and the
dispatcher picks the *story*.

**Root cause.** `select_story` ranks on `(intent_score, entity_match, confidence)`.
Intent leads deliberately, because defect 4 established that retrieval confidence is
normalised within each story's own candidate pool and is therefore not comparable
across pools. That fix is correct. It is also almost never in effect.

Sweeping `_intent_score` over all 45 eval queries against their agent's three stories:

    non-zero intent scores: 9 of 135 (story, query) pairs

All nine are `business_marketing`, and the reason is one line of lookup:

    STORY_INTENT_TERMS = {'BM-1': {...}, 'BM-2': {...}, 'BM-3': {...}}

Three of fifteen stories have an entry. `_intent_score` returns `0.0` immediately for
the other twelve, so for four of the five agents the ranking key degenerates to
`(0, entity_match, confidence)` and the system silently reverts to exactly the
cross-pool confidence comparison defect 4 called noise.

Worth being precise about what is and is not missing. Every `UserStory` *does* carry a
`routing_intent` label, all fifteen of them (`order_shipping.order_status`,
`order_shipping.damage_claim`, and so on). `_intent_score` does not read that field. It
reads a separate hand-maintained term table that was only ever filled in for the agent
the fix was developed against. The data needed to rank on intent exists; the ranking
function does not use it.

How much of the eval set rests on that comparison:

    winning resolve method across 45 rows:  entity_id_match 29, lexical_retrieval 16
    rows where more than one story competed: 35
      cross-pool margin  min 0.0   median 0.132   max 0.45
      rows decided by a margin below 0.05:  12

Twelve of thirty-five contested selections turn on less than 0.05 of a quantity the
project's own analysis says cannot be compared across pools. The warranty query that
routes correctly does so on a margin of 0.010 (OS-2 0.571 vs OS-1 0.561). It is right
by luck, not by construction.

**Why the harness misses it.** `select_story` makes zero mis-selections on the eval
set: 45/45, genuinely. The eval queries mostly carry an entity id, which routes them
through `entity_id_match` and past the fragile path entirely, or they carry corpus
vocabulary distinctive enough to win comfortably. The harness never asks what happens
to a phrasing that has neither. Confidence saturation, defect 2, is also still live
here one level up: "cancel my order and get a refund" gives OS-3 a saturated 1.0
against OS-2's 0.55, which is defect 2's exact signature relocated from `resolve()` to
the dispatcher.

**What this means.** A green suite is evidence about the queries in the suite, not
about the mechanism. Three of the five documented defects were about confidence being
trusted beyond what it can carry, the fix addressed it in one agent, and the eval set
could not show that the other four were unprotected because every eval row avoids the
unprotected path.

**Not fixed here, on purpose.** The shape of the fix is clear enough: derive intent
terms for all fifteen stories rather than hand-maintaining a table for three, assert at
import that every story in `STORY_HANDLERS` has a non-empty and mutually distinctive
term set, and add eval rows that deliberately omit entity ids so the unprotected path
is actually exercised. Deriving them from `routing_intent` plus `responsibility` is the
obvious candidate and is not obviously sufficient, because distinctiveness across three
stories in the same agent is the hard part.

That is design work with its own eval requirements, not a patch. Shipping it unverified
would repeat the exact mistake being documented: a confidence fix that looked complete
and covered one agent out of five.

---

## Defect 7 - two passing eval rows can never be reached through the graph

Found by `run_trajectory_evals.py`.

BM-3 is written to report owned brand metrics and decline the competitor half of the
question. Two of its three eval rows contain "competitors" or "competing brands". The
policy pre-filter matches those words and sends the request to `human_review` before
any agent runs, so the user gets no brand metrics and no BM-3 answer.

`run_story_evals.py` passes both rows because it calls the handler directly and skips
the router. The third row says "rank against other connected fitness brands", which
the pattern does not match, so it does reach BM-3.

**Not fixed here.** The two documented policies contradict each other, and which one
wins is a product decision: either the pre-filter lets a mixed request through to BM-3,
which already refuses the comparison, or BM-3's mixed-request rows are wrong.

---

## Reproducing the eval results

    python code/validate_data.py --data data/    # referential integrity
    python code/run_story_evals.py               # 15 stories, 45 rows, no model calls
    python code/run_router_evals.py --offline    # policy pre-filter gate, no model calls
    python code/run_router_evals.py              # adds router accuracy, needs an API key
    python code/run_trajectory_evals.py          # path through the graph, no model calls;
                                                 # needs requirements-dev.txt

Everything except the full `run_router_evals.py` runs without an API key. Numbers
reported in the README are produced by these commands, not transcribed.
