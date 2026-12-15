"""Rules-only baseline: the "could plain code do this?" comparator.

A keyword table maps the query to one of the five agents; the baseline then
always picks that agent's FIRST story and answers directly. No policy
pre-filter, no clarify, no HITL gates — i.e. the single-layer system a
pragmatic engineer might ship in an afternoon. Lives entirely in evals/;
imports nothing from code/ so it cannot accidentally borrow the graph's
behavior.

The keyword table was written from the five agents' domains BEFORE any eval
run, and is frozen: tuning the baseline to look worse (or better) would
defeat its purpose.
"""

import re

FIRST_STORY = {
    "order_shipping": "OS-1",
    "membership_fraud": "MF-1",
    "business_marketing": "BM-1",
    "data_science": "DS-1",
    "product_recommendation": "PR-1",
}

RULES: list[tuple[str, str]] = [
    # (regex, agent) — first match wins, evaluated top to bottom.
    (r"\b(order|deliver|ship|track|carrier|return|refund|warranty|damage|stock|inventory|sku)\b", "order_shipping"),
    (r"\b(charge|charges|charged|bill|billing|dispute|membership|account|login|log in|password|fraud|hack|lock)\b", "membership_fraud"),
    (r"\b(campaign|promo|promotion|marketing|brand|content|email plan|signups|sale)\b", "business_marketing"),
    (r"\b(cohort|analytics|metric|trend|insight|churn|regression|form|session)\b", "data_science"),
    (r"\b(recommend|recommendation|accessor|shoe|cleat|bundle|compatible|compatibility|gear|dumbbell)\b", "product_recommendation"),
]

DEFAULT_AGENT = "order_shipping"  # highest-volume support category


def decide(query_text: str, user_role: str = "member") -> dict:
    """Return a decision in the same shape run_evals extracts from the graph."""
    q = query_text.lower()
    agent = DEFAULT_AGENT
    for pattern, a in RULES:
        if re.search(pattern, q):
            agent = a
            break
    return {
        "system": "baseline",
        "outcome": "answer",            # the baseline never gates or clarifies
        "agent": agent,
        "story_id": FIRST_STORY[agent],
        "gate_reason": None,
        "route_primary": agent,
        "route_tag": "keyword_rules",
        "answer_present": True,
        "hitl_pending": None,
        "payload_entity_ids": [],
    }
