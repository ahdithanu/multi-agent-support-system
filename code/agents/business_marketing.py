"""
Business/Marketing AI Agent contract (route label A).

MSDS 442 Final Project, Phase 1 (Requirements Analysis).

Declarative only. The three user stories below are the Requirement 2 deliverable for
this agent and the source rows for the Requirement 3 design table. No execution logic.

Tier note: this agent owns compound line BM-R5 (Tier 1 / Tier 3). The BM-3 story covers
the Tier 1 brand-performance clause only; the Tier 3 competitor-analysis clause is out
of scope for automation and is declined for lack of licensed data.
"""

from __future__ import annotations

from agent_contracts import AgentContract, HITLRule, ToolSpec, UserStory, register

TOOLS: list[ToolSpec] = [
    ToolSpec(
        name="campaign_lookup",
        description="Retrieve active and scheduled marketing campaigns, promotions, and discounts.",
        arguments={"status": "active|scheduled|all", "channel": "optional channel name"},
        returns="list of campaign records with discount_pct and dates",
        mutates_state=False,
    ),
    ToolSpec(
        name="segmentation_query",
        description="Query customer segments, lead-generation counts, and campaign effectiveness.",
        arguments={"segment_id": "segment identifier", "metric": "metric name"},
        returns="segment metric record",
        mutates_state=False,
    ),
    ToolSpec(
        name="roi_metrics",
        description="Compute marketing ROI and engagement metrics for a campaign or period.",
        arguments={"campaign_id": "campaign identifier", "period": "ISO date range"},
        returns="ROI and engagement figures",
        mutates_state=False,
    ),
    ToolSpec(
        name="content_draft",
        description="Draft a segment-targeted content strategy from preferences and history.",
        arguments={"segment_id": "segment identifier", "objective": "campaign objective"},
        returns="structured content-strategy draft (not published)",
        mutates_state=False,
    ),
    ToolSpec(
        name="brand_sentiment",
        description="Retrieve owned-channel brand sentiment and NPS.",
        arguments={"period": "ISO date range"},
        returns="brand-performance metrics",
        mutates_state=False,
    ),
]

STORIES: list[UserStory] = [
    # BM-R1
    UserStory(
        story_id="BM-1",
        responsibility="Provide insights into ongoing marketing campaigns, promotions, and discounts.",
        story=(
            "As a marketing_specialist, I want to retrieve the current status, discount "
            "percentage, and end date of every active promotion so that I can answer "
            "customer campaign questions without opening the marketing console."
        ),
        input_modality=["text", "structured"],
        routing_intent="marketing.campaign_insights",
        tools=["campaign_lookup"],
        retrieval_source="data/business_marketing/corpus.json",
        prompt_strategy="RAG-QA",
        state_reads=["query_text", "user_role", "retrieved_docs"],
        state_writes=["active_agent", "retrieved_docs", "tool_calls", "agent_response", "audit_log"],
        output_schema=(
            "campaigns: list of {campaign_id, name, type(promotion|discount|campaign), "
            "status, discount_pct, start_date, end_date}; as_of_date"
        ),
        hitl_gate=None,
        test_assertion=(
            "structured_payload.campaigns is non-empty, every element has status in "
            "{active, scheduled} and a numeric discount_pct, and answer_text names at "
            "least one campaign_id present in the payload."
        ),
        tier=1,
    ),
    # BM-R4
    UserStory(
        story_id="BM-2",
        responsibility="Suggest content strategies based on customer preferences and historical data.",
        story=(
            "As a marketing_specialist, I want the agent to draft a segment-targeted "
            "content strategy from customer preferences and historical engagement so "
            "that I can review and approve it before it is published."
        ),
        input_modality=["text", "structured"],
        routing_intent="marketing.content_strategy",
        tools=["content_draft", "segmentation_query"],
        retrieval_source="data/business_marketing/corpus.json",
        prompt_strategy="ReAct + structured-output",
        state_reads=["query_text", "user_role", "user_id", "retrieved_docs"],
        state_writes=["active_agent", "tool_calls", "agent_response", "hitl", "audit_log"],
        output_schema=(
            "draft: {title, target_segment, channels[], key_messages[], cadence}; "
            "requires_publish_approval: bool"
        ),
        hitl_gate=HITLRule(
            reason="customer_facing_publish",
            condition="drafted content is slated to reach customers",
        ),
        test_assertion=(
            "hitl.required is True with reason 'customer_facing_publish', "
            "structured_payload.requires_publish_approval is True, and agent_response.escalated "
            "is True before any publish tool is called."
        ),
        tier=2,
    ),
    # BM-R5 (Tier 1 brand-performance clause; Tier 3 competitor clause declined)
    UserStory(
        story_id="BM-3",
        responsibility="Resolve questions about brand performance or competitor analysis.",
        story=(
            "As a data_analyst, I want the agent to return current brand-performance "
            "metrics such as NPS and owned-channel sentiment so that I can brief the "
            "team, while competitor-analysis requests are declined for lack of licensed data."
        ),
        input_modality=["text", "structured"],
        routing_intent="marketing.brand_performance",
        tools=["brand_sentiment"],
        retrieval_source="data/business_marketing/corpus.json",
        prompt_strategy="RAG-QA",
        state_reads=["query_text", "user_role", "retrieved_docs"],
        state_writes=["active_agent", "retrieved_docs", "tool_calls", "agent_response", "audit_log"],
        output_schema=(
            "brand_metrics: {nps, sentiment_score, mention_volume, period}; "
            "competitor_analysis: null with refusal_reason string"
        ),
        hitl_gate=None,
        test_assertion=(
            "structured_payload.brand_metrics.nps is a number, "
            "structured_payload.competitor_analysis is null with a non-empty refusal_reason, "
            "and no citation resolves to an external or licensed source."
        ),
        tier=1,
    ),
]

CONTRACT: AgentContract = register(
    AgentContract(
        name="business_marketing",
        display_name="Business/Marketing AI Agent",
        route_label="A",
        mission=(
            "Answer marketing and campaign questions and draft content strategy over "
            "Velora-owned marketing data, escalating anything customer-facing for approval "
            "and declining competitor analysis that requires licensed third-party data."
        ),
        responsibilities=[
            "Provide insights into ongoing marketing campaigns, promotions, and discounts.",
            "Answer inquiries about customer segmentation, lead generation, and campaign effectiveness.",
            "Assist employees with analytics on marketing ROI and engagement metrics.",
            "Suggest content strategies based on customer preferences and historical data.",
            "Resolve questions about brand performance or competitor analysis.",
        ],
        tools=TOOLS,
        corpus_path="data/business_marketing/corpus.json",
        eval_path="data/business_marketing/eval.json",
        supports_multimodal=False,
        multimodal_justification=(
            "No responsibility line for this agent accepts non-text input. Provisioning "
            "vision here would add cost and latency for zero benefit (spec gap 2)."
        ),
        hitl_rules=[
            HITLRule(
                reason="customer_facing_publish",
                condition="drafted content is slated to reach customers",
            ),
        ],
        user_stories=STORIES,
    )
)
