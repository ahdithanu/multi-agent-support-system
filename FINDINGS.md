# Failure analysis

Four defects surfaced during implementation. All four produced confident,
plausible, **wrong answers** rather than errors, and all four were caught by the
eval harness rather than by reading the code. A fifth, found later while
building the HTTP trace layer, is included at the end because it is the same
class of problem.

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

## Reproducing the eval results

    python code/validate_data.py --data data/    # referential integrity
    python code/run_story_evals.py               # 15 stories, 45 rows, no model calls
    python code/run_router_evals.py --offline    # policy pre-filter gate, no model calls
    python code/run_router_evals.py              # adds router accuracy, needs an API key

The first three need no API key. Numbers reported in the README are produced by
these commands, not transcribed.
