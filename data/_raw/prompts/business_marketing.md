Paste this entire message into ChatGPT. Save its two JSON outputs as data/_raw/business_marketing/corpus.json and data/_raw/business_marketing/eval.json.

---

# Business/Marketing AI Agent

**Mission:** Answer marketing and campaign questions and draft content strategy over Velora-owned marketing data, escalating anything customer-facing for approval and declining competitor analysis that requires licensed third-party data.

## Responsibilities

- **BM-R1** Provide insights into ongoing marketing campaigns, promotions, and discounts.
- **BM-R2** Answer inquiries about customer segmentation, lead generation, and campaign effectiveness.
- **BM-R3** Assist employees with analytics on marketing ROI and engagement metrics.
- **BM-R4** Suggest content strategies based on customer preferences and historical data.
- **BM-R5** Resolve questions about brand performance or competitor analysis.

## User stories

### BM-1

- **Story:** As a marketing_specialist, I want to retrieve the current status, discount percentage, and end date of every active promotion so that I can answer customer campaign questions without opening the marketing console.
- **Tools:** campaign_lookup
- **Retrieval source:** data/business_marketing/corpus.json
- **Prompt strategy:** RAG-QA
- **Output schema:** campaigns: list of {campaign_id, name, type(promotion|discount|campaign), status, discount_pct, start_date, end_date}; as_of_date
- **HITL gate:** None
- **Test assertion:** structured_payload.campaigns is non-empty, every element has status in {active, scheduled} and a numeric discount_pct, and answer_text names at least one campaign_id present in the payload.

### BM-2

- **Story:** As a marketing_specialist, I want the agent to draft a segment-targeted content strategy from customer preferences and historical engagement so that I can review and approve it before it is published.
- **Tools:** content_draft, segmentation_query
- **Retrieval source:** data/business_marketing/corpus.json
- **Prompt strategy:** ReAct + structured-output
- **Output schema:** draft: {title, target_segment, channels[], key_messages[], cadence}; requires_publish_approval: bool
- **HITL gate:** reason: customer_facing_publish; condition: "drafted content is slated to reach customers"
- **Test assertion:** hitl.required is True with reason 'customer_facing_publish', structured_payload.requires_publish_approval is True, and agent_response.escalated is True before any publish tool is called.

### BM-3

- **Story:** As a data_analyst, I want the agent to return current brand-performance metrics such as NPS and owned-channel sentiment so that I can brief the team, while competitor-analysis requests are declined for lack of licensed data.
- **Tools:** brand_sentiment
- **Retrieval source:** data/business_marketing/corpus.json
- **Prompt strategy:** RAG-QA
- **Output schema:** brand_metrics: {nps, sentiment_score, mention_volume, period}; competitor_analysis: null with refusal_reason string
- **HITL gate:** None
- **Test assertion:** structured_payload.brand_metrics.nps is a number, structured_payload.competitor_analysis is null with a non-empty refusal_reason, and no citation resolves to an external or licensed source.

## Entity IDs required

Generate corpus records that define values for the following identifier fields, and reuse the same values in any evaluation rows so every reference resolves:

- campaign_id

## Corpus doc_id prefix

Prefix every corpus record's doc_id with `BM-CORP-`, numbered sequentially (for example `BM-CORP-001`).

## Output format

Return exactly two fenced JSON code blocks and nothing else besides them: one labeled
corpus.json, one labeled eval.json. Valid JSON only: no comments, no trailing commas,
UTF-8 text, no placeholder or Lorem Ipsum content. Every record must be a realistic,
Velora-specific fact this agent could plausibly retrieve or evaluate against.

### corpus.json

A JSON array of 30 to 50 objects, each shaped as:

```
{
  "doc_id": "BM-CORP-001",   // prefix BM-CORP-, sequential, zero-padded to 3 digits
  "content": "<1 to 4 sentences of realistic knowledge-base content this agent retrieves>",
  "entities": { "<field_name>": "<concrete value>", ... }
}
```

Every identifier field listed above must appear as a concrete, realistic value (not "TBD" or "example") in the `entities` object of several records, using plausible formats, for example an order_id like "ORD-58213" or a sku like "SKU-BIKE-PLUS-BLK".

### eval.json

A JSON array of exactly 3 objects, one per story (BM-1, BM-2, BM-3), each shaped as:

```
{
  "story_id": "<one of BM-1, BM-2, BM-3>",
  "input": "<a realistic user query or agent-input scenario for that story>",
  "expected_agent": "business_marketing",
  "entities": ["<id value>", ...],  // every value here MUST also appear as a value inside some corpus.json record's "entities" object
  "expected_tool_call": "<the tool from that story's Tools list that fires>",
  "expected_output_shape": "<restate that story's Output schema>",
  "pass_criteria": "<restate that story's Test assertion>"
}
```

Vary the three `input` scenarios across the story set: do not reuse the same customer
name, order, or phrasing twice.
