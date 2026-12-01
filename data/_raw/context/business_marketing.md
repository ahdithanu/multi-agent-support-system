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
