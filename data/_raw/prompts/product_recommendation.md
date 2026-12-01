Paste this entire message into ChatGPT. Save its two JSON outputs as data/_raw/product_recommendation/corpus.json and data/_raw/product_recommendation/eval.json.

---

# Product Recommendation AI Agent

**Mission:** Recommend products and answer feature, compatibility, and availability questions over owned catalog and preference data, gating any cross-sell offer that reaches customers for approval.

## Responsibilities

- **PR-R1** Suggest personalized fitness equipment, apparel, or accessories based on user preferences.
- **PR-R2** Answer questions about product features, compatibility, or pricing.
- **PR-R3** Assist employees with cross-selling strategies or product bundling insights.
- **PR-R4** Provide information about best-selling or trending items on the platform.
- **PR-R5** Address customer concerns about product availability or recommendations.

## User stories

### PR-1

- **Story:** As a member, I want the agent to recommend accessories matched to my equipment and workout history so that I can find relevant add-ons without browsing the full catalog.
- **Tools:** recommend
- **Retrieval source:** data/product_recommendation/corpus.json
- **Prompt strategy:** RAG-QA
- **Output schema:** recommendations: list of {product_id, name, category, price, rationale}; based_on: {preferences[], history_refs[]}
- **HITL gate:** None
- **Test assertion:** structured_payload.recommendations has length between 1 and 5, every element has a product_id present in data/product_recommendation/corpus.json, and each carries a non-empty rationale.

### PR-2

- **Story:** As a member, I want the agent to check the photo of my equipment setup and confirm whether a given accessory is compatible so that I can order the correct part.
- **Tools:** setup_vision, product_catalog
- **Retrieval source:** data/product_recommendation/corpus.json
- **Prompt strategy:** ReAct + structured-output
- **Output schema:** compatibility: {product_id, compatible: bool, reason}; detected_equipment: string; specs: {key: value}
- **HITL gate:** None
- **Test assertion:** input includes an image attachment; structured_payload.compatibility.compatible is a boolean with a non-empty reason, structured_payload.detected_equipment is non-empty, and hitl.required is False.

### PR-3

- **Story:** As a marketing_specialist, I want the agent to assemble a cross-sell bundle with its margin and target segment so that I can approve it before it is published to the storefront.
- **Tools:** bundle_builder, product_catalog
- **Retrieval source:** data/product_recommendation/corpus.json
- **Prompt strategy:** structured-output
- **Output schema:** bundle: {bundle_id, items: list of {product_id, qty}, bundle_price, margin_pct, target_segment}; requires_publish_approval: bool
- **HITL gate:** reason: customer_facing_publish; condition: "bundle offer is slated to publish to customers"
- **Test assertion:** hitl.required is True with reason 'customer_facing_publish', structured_payload.bundle.margin_pct is numeric, and the bundle is not published while hitl.decision != 'approved'.

## Entity IDs required

Generate corpus records that define values for the following identifier fields, and reuse the same values in any evaluation rows so every reference resolves:

- bundle_id
- product_id

## Corpus doc_id prefix

Prefix every corpus record's doc_id with `PR-CORP-`, numbered sequentially (for example `PR-CORP-001`).

## Output format

Return exactly two fenced JSON code blocks and nothing else besides them: one labeled
corpus.json, one labeled eval.json. Valid JSON only: no comments, no trailing commas,
UTF-8 text, no placeholder or Lorem Ipsum content. Every record must be a realistic,
Velora-specific fact this agent could plausibly retrieve or evaluate against.

### corpus.json

A JSON array of 30 to 50 objects, each shaped as:

```
{
  "doc_id": "PR-CORP-001",   // prefix PR-CORP-, sequential, zero-padded to 3 digits
  "content": "<1 to 4 sentences of realistic knowledge-base content this agent retrieves>",
  "entities": { "<field_name>": "<concrete value>", ... }
}
```

Every identifier field listed above must appear as a concrete, realistic value (not "TBD" or "example") in the `entities` object of several records, using plausible formats, for example an order_id like "ORD-58213" or a sku like "SKU-BIKE-PLUS-BLK".

### eval.json

A JSON array of exactly 3 objects, one per story (PR-1, PR-2, PR-3), each shaped as:

```
{
  "story_id": "<one of PR-1, PR-2, PR-3>",
  "input": "<a realistic user query or agent-input scenario for that story>",
  "expected_agent": "product_recommendation",
  "entities": ["<id value>", ...],  // every value here MUST also appear as a value inside some corpus.json record's "entities" object
  "expected_tool_call": "<the tool from that story's Tools list that fires>",
  "expected_output_shape": "<restate that story's Output schema>",
  "pass_criteria": "<restate that story's Test assertion>"
}
```

Vary the three `input` scenarios across the story set: do not reuse the same customer
name, order, or phrasing twice.
