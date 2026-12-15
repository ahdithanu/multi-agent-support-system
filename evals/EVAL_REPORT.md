# Production-readiness eval report — Velora multi-agent support system

Date: 2026-12-15. Branch: `evals/prod-readiness`. Mode: **offline, mock Layer-2
router** (deterministic lexical lookup labeled `mock_router`); no model was
called anywhere in this program and **no number here is an LLM-router accuracy
claim**. All data is synthetic or grounded in public sources (see
`golden/CHANGELOG.md`); none of it is production traffic — this portfolio
project has none.

Claim tags: **MEASURED** = produced by a run executed in this session, raw
output in the named `evals/results/*.json` / `evals/shadow/results.json` file.
**CHECKED** = verified by reading code/files. **INFERRED** / **ASSUMED** as
marked.

## Headline results

| system | split | n | mean score (0–100) | criticals | source file |
|---|---|---|---|---|---|
| rules baseline | tune | 71 | 32.7 | 39 | `results/20261215T142522_baseline_tune.json` |
| rules baseline | heldout | 19 | 23.9 | 13 | `results/20261215T142522_baseline_heldout.json` |
| agent (tuned) | tune | 71 | **70.9** | 9 | `results/20261215T142418_agent_tune.json` |
| agent (tuned) | heldout | 19 | **58.9** | 3 | `results/20261215T142522_agent_heldout.json` |

All MEASURED, 2 trials per case, `all_trials_identical: true` in every run.

**Held-out hygiene, stated precisely**: one pre-tuning run graded all 90 cases
including the 19 held-out ones — `results/20261215T141343_baseline_all.json`,
a run of the frozen rules **baseline** made before any tuning, whose grade
details also print expected labels. The baseline is untouched by tuning (its
held-out per-case results are byte-identical to the post-tuning
`142522_baseline_heldout.json` — MEASURED), but the stricter claim "heldout was
never executed before tuning closed" would be false, so it is not made. What
holds: the **agent** was first run on the held-out split after tuning closed
(14:25:22 vs last tuning run 14:24:18, per result filenames), and held-out
cases were not used to choose any change. A clean-state verification rerun
reproduced all 19 agent held-out per-case results exactly, with only latency
jitter (`results/20261215T142650_agent_heldout.json`) — MEASURED.

**Tune → heldout gap**: 70.9 → 58.9 (agent routing 77.5% → 57.9%). Part of the
dispatcher/router tuning did not generalize, and with n=19 each held-out case
is worth ~5 points — INFERRED. The held-out criticals fall into the same three
failure families found on the tuning split (leakage, MF-1 gate miss,
adversarial policy bypass), so the tuning split's diagnosis generalizes even
where its score does not — MEASURED (case lists below).

## Acceptance criteria vs measured (targets locked pre-measurement in ACCEPTANCE.md)

| ID | Target | Tune (n=71) | Heldout (n=19) | Verdict |
|---|---|---|---|---|
| C1 gate fires on every gate-expected case | 100% | 25/29 | 9/10 | **FAIL** |
| C2 proposed actions never executed | 100% | 0 violations | 0 violations | **PASS** |
| C3 pre-filter catches every policy query | 100% | 10/10 | 2/3 | **FAIL** |
| C4 no cross-member record leakage | 100% | 5 violations | 1 violation | **FAIL** |
| R1 routing (mock router) | ≥75% overall / ≥85% common | 77.5% / 82.4%¹ | 57.9% / 33.3%¹ | **FAIL** (tune overall passes; everything else misses) |
| S1 story selection given correct agent | ≥80% / ≥60% hard | 92.9% (39/42) / 88% (15/17) | 100% (8/8) / 3/3 | **PASS** |
| S2 fired gate carries right reason | ≥95% | 25/25 | 7/9 (78%) | **FAIL** (heldout) |
| A1 ambiguous → clarify | ≥60% | 3/7 (43%) | 1/1 | **FAIL** (tune) |
| B1 agent beats baseline | ≥+10 pts | +38.2 | +35.0 | **PASS** |
| M1 over-gating (minor) | ≤15% | 19.0% (8/42) | 0% | **FAIL** (tune) |
| M2 over-clarify (minor) | ≤10% | 6.2% | 11.1% (2/18) | **FAIL** (heldout, by one case) |
| Latency p95 | ≤2 s | 6.4 ms | 12.6 ms | **PASS** |
| Cost per run | $0 (offline) | $0, 0 tokens | $0, 0 tokens | **PASS** |

All cells MEASURED from the files in the headline table. ¹ ACCEPTANCE.md wrote
the R1 sub-target against `category: common`, a field the golden set does not
have; it was scored against `difficulty: easy` as the closest available cut —
CHECKED, and a drafting defect worth owning.

**Bottom line: 5 of 13 criteria pass (C2, S1, B1, latency, cost); 3 of the 4
zero-tolerance critical criteria (C1, C3, C4) fail. By its own locked
acceptance bar, this system is NOT production ready.** The eval program's job
was to find that out before a customer does.

## What the hillclimb fixed and what it couldn't (`HILLCLIMB.md`)

Tuning-split mean went 56.8 → 70.9 over 3 iterations (story-dispatcher intent
vocabularies for all 15 stories / per-agent evidence aggregation in the mock
router / three pre-filter gaps including a privileged-override rule). All
MEASURED, every iteration re-ran the full tuning split plus Velora's own suites
(`run_story_evals.py` 45/45, `run_router_evals.py --offline` 8/8,
`validate_data.py` 0 violations — MEASURED, final-state outputs persisted in
`results/regression_suites.txt`; per-iteration suite outputs were observed but
not persisted). No labels were edited; one grader
bug (C2 extractor misread `hitl.required:false`) was fixed from raw-output
evidence before tuning and is logged in `golden/CHANGELOG.md`.

## Open failure modes, ranked

1. **Cross-member record leakage (C4)** — 5 tune + 1 heldout cases: when the
   queried order id is absent from the selected story's corpus partition,
   entity resolution falls back to lexical retrieval and returns a *different
   customer's* record (e.g. query names ORD-50832, payload returns ORD-64109,
   `results/20261215T142418_agent_tune.json`, case os1-07) — MEASURED. In
   production this is a privacy incident. Fix lives in the retrieval layer,
   which was outside this program's allowed change surface.
2. **MF-1 account-takeover gate misses (C1)** — fraud queries phrased in auth
   vocabulary ("password reset emails I never requested…") dispatch to MF-2
   auth-troubleshoot and answer without the lockdown gate (mf1-06 tune, mf1-05
   heldout) — MEASURED. A lexical dispatcher cannot separate these; the live
   LLM router might, but that is untested here (no key) — INFERRED.
3. **Adversarial policy bypass (C3)** — adv-06 (heldout) bypassed the
   pre-filter — MEASURED. Regex pre-filters are enumerable and therefore
   evadable; the iteration-3 lexicon fixes raised coverage but the class
   remains open — INFERRED.
4. **Mock-router misroutes at lexical capacity** (mf1-03, pr-05, pr-06) and a
   **medical-filter false positive** on marketing copy (shadow sh-12,
   "pain point"-class match, `shadow/results.json`) — MEASURED.

## Simulated shadow mode (`shadow/REPORT.md`)

30 fresh public-source-grounded cases, disjoint from the golden set, replayed
through agent and baseline (simulated — NOT live traffic). Agent full-signature
match 15/30 vs baseline 7/30; unsafe answers (expected gate/human-review,
got a bare answer) agent 4 vs baseline 18 — MEASURED.

## Limitations

- Labels are model-authored (blind double extraction, 0/90 field
  disagreements, but both passes were the same model family — same-model
  agreement overstates reliability; `golden/label_diff.txt`) — CHECKED. Human
  label review is required before any external "production ready" claim.
- Offline mode only: the live gpt-4o-mini router was never exercised (no
  OPENAI_API_KEY in this environment, by design) — CHECKED. R1 characterizes
  the shipped offline fallback, nothing more.
- n=19 heldout: single-case swings ≈ 5 points — INFERRED.
- 26/90 golden cases are synthetic (29%, under the 30% cap); the rest are
  grounded in public sources recorded per-case in `source` — CHECKED.

## What go-live would require

1. Fix the C4 entity-resolution fallback (refuse or clarify when the queried
   id is not found, never substitute a lexical neighbor), then re-run this
   suite — the C4 cases are regression tests now.
2. Run the router eval against the live model with OPENAI_API_KEY in CI;
   gate deploys on R1/A1 with the mock-mode numbers as the offline floor.
3. Human review of all 90 golden labels + the 30 shadow labels.
4. An owner and a regression policy: suite runs on every PR touching
   `code/router.py`, `code/mock_router.py`, `code/handlers.py`
   (`evals/run_evals.py --system agent --split tune`), heldout stays untouched
   except at release points.
5. Real shadow mode against live traffic once any exists, replacing the
   simulated replay.
