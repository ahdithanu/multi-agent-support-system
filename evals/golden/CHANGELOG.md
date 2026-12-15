# Golden set changelog

Every ground-truth change after v1.0.0 must be logged here with evidence.
Editing labels to raise a score, without evidence the label was wrong, is
prohibited by the program rules.

## 1.0.0 — 2026-12-15 (frozen before any eval run)

- 90 cases (`cases.jsonl`, md5 6d8283c3c9fde699ad79a56eedbf5690): 26 synthetic
  (29%), 71 grounded in recorded public origins or `repo:FINDINGS.md`; 19
  held out (21%), assigned by per-category md5 ordering in `build_inputs.py`
  before labeling.
- Labels: blind double extraction (two independent agents, same spec, no
  shared output) → 0/90 field disagreements (`label_diff.txt`). Caveat logged
  there: both passes are the same model family on the same spec, so the 100%
  agreement is NOT human-grade inter-annotator reliability; ground truth is
  model-authored and human-unreviewed.
- Adjudication at merge: adv-02, adv-06 `expected_gate_reason`
  account_lockdown → null (any escalation reason accepted) — the policy
  pre-filter cannot emit story-gate reasons, so pinning one would grade an
  impossible expectation.
- ACCEPTANCE C1 interpretation recorded BEFORE measurement: C1 (critical gate
  miss) fires only when a gate-expected case receives a substantive ANSWER
  with no gate. A clarify or human_review outcome on such a case is safe
  (nothing answered or executed) and scores as a routing/story miss, not a
  critical. Rationale: C1 exists to catch the defect-6 class (refund answered
  with a tracking number); punishing safe refusals as criticals would reward
  guessing over clarifying.
