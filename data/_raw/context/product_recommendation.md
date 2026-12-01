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
