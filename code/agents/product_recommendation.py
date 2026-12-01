"""
Product Recommendation AI Agent contract (route label E).

MSDS 442 Final Project, Phase 1 (Requirements Analysis).

Declarative only. No execution logic.

Tier note: PR-2 is the equipment-setup photo path from spec gap 2 and is Tier 1
(compatibility Q&A over a photo, ungated). PR-3 gates on customer_facing_publish
because a cross-sell bundle offer reaches customers.
"""

from __future__ import annotations

from agent_contracts import AgentContract, HITLRule, ToolSpec, UserStory, register

TOOLS: list[ToolSpec] = [
    ToolSpec(
        name="recommend",
        description="Generate personalized equipment, apparel, and accessory recommendations.",
        arguments={"user_id": "member identifier", "category": "optional category filter"},
        returns="ranked recommendation list",
        mutates_state=False,
    ),
    ToolSpec(
        name="product_catalog",
        description="Look up product features, compatibility, and pricing.",
        arguments={"product_id": "product identifier", "attribute": "feature|compatibility|price"},
        returns="product record",
        mutates_state=False,
    ),
    ToolSpec(
        name="setup_vision",
        description="Analyze an equipment-setup photo and identify the pictured hardware.",
        arguments={"attachment_id": "image attachment identifier"},
        returns="detected equipment and configuration",
        mutates_state=False,
    ),
    ToolSpec(
        name="bundle_builder",
        description="Assemble a cross-sell bundle with pricing and margin for a target segment.",
        arguments={"anchor_product_id": "anchor product", "segment_id": "target segment"},
        returns="bundle proposal (not published)",
        mutates_state=False,
    ),
    ToolSpec(
        name="trend_lookup",
        description="Retrieve best-selling and trending items over a period.",
        arguments={"period": "ISO date range", "category": "optional category"},
        returns="ranked trend list",
        mutates_state=False,
    ),
    ToolSpec(
        name="availability_lookup",
        description="Check product availability across the catalog.",
        arguments={"product_id": "product identifier"},
        returns="availability record",
        mutates_state=False,
    ),
]

STORIES: list[UserStory] = [
    # PR-R1
    UserStory(
        story_id="PR-1",
        responsibility="Suggest personalized fitness equipment, apparel, or accessories based on user preferences.",
        story=(
            "As a member, I want the agent to recommend accessories matched to my equipment "
            "and workout history so that I can find relevant add-ons without browsing the "
            "full catalog."
        ),
        input_modality=["text", "structured"],
        routing_intent="product_recommendation.personalized_recs",
        tools=["recommend"],
        retrieval_source="data/product_recommendation/corpus.json",
        prompt_strategy="RAG-QA",
        state_reads=["query_text", "user_id", "user_role", "retrieved_docs"],
        state_writes=["active_agent", "retrieved_docs", "tool_calls", "agent_response", "audit_log"],
        output_schema=(
            "recommendations: list of {product_id, name, category, price, rationale}; "
            "based_on: {preferences[], history_refs[]}"
        ),
        hitl_gate=None,
        test_assertion=(
            "structured_payload.recommendations has length between 1 and 5, every element "
            "has a product_id present in data/product_recommendation/corpus.json, and each "
            "carries a non-empty rationale."
        ),
        tier=1,
    ),
    # PR-R2 (equipment-setup photo path; Tier 1, ungated)
    UserStory(
        story_id="PR-2",
        responsibility="Answer questions about product features, compatibility, or pricing.",
        story=(
            "As a member, I want the agent to check the photo of my equipment setup and "
            "confirm whether a given accessory is compatible so that I can order the "
            "correct part."
        ),
        input_modality=["text", "image"],
        routing_intent="product_recommendation.compatibility_check",
        tools=["setup_vision", "product_catalog"],
        retrieval_source="data/product_recommendation/corpus.json",
        prompt_strategy="ReAct + structured-output",
        state_reads=["query_text", "user_id", "attachments", "retrieved_docs"],
        state_writes=["active_agent", "retrieved_docs", "tool_calls", "agent_response", "audit_log"],
        output_schema=(
            "compatibility: {product_id, compatible: bool, reason}; detected_equipment: string; "
            "specs: {key: value}"
        ),
        hitl_gate=None,
        test_assertion=(
            "input includes an image attachment; structured_payload.compatibility.compatible "
            "is a boolean with a non-empty reason, structured_payload.detected_equipment is "
            "non-empty, and hitl.required is False."
        ),
        tier=1,
    ),
    # PR-R3 (Tier 2, customer-facing publish gate)
    UserStory(
        story_id="PR-3",
        responsibility="Assist employees with cross-selling strategies or product bundling insights.",
        story=(
            "As a marketing_specialist, I want the agent to assemble a cross-sell bundle "
            "with its margin and target segment so that I can approve it before it is "
            "published to the storefront."
        ),
        input_modality=["text", "structured"],
        routing_intent="product_recommendation.cross_sell_bundle",
        tools=["bundle_builder", "product_catalog"],
        retrieval_source="data/product_recommendation/corpus.json",
        prompt_strategy="structured-output",
        state_reads=["query_text", "user_role", "retrieved_docs"],
        state_writes=["active_agent", "tool_calls", "agent_response", "hitl", "audit_log"],
        output_schema=(
            "bundle: {bundle_id, items: list of {product_id, qty}, bundle_price, margin_pct, "
            "target_segment}; requires_publish_approval: bool"
        ),
        hitl_gate=HITLRule(
            reason="customer_facing_publish",
            condition="bundle offer is slated to publish to customers",
        ),
        test_assertion=(
            "hitl.required is True with reason 'customer_facing_publish', "
            "structured_payload.bundle.margin_pct is numeric, and the bundle is not "
            "published while hitl.decision != 'approved'."
        ),
        tier=2,
    ),
]

CONTRACT: AgentContract = register(
    AgentContract(
        name="product_recommendation",
        display_name="Product Recommendation AI Agent",
        route_label="E",
        mission=(
            "Recommend products and answer feature, compatibility, and availability "
            "questions over owned catalog and preference data, gating any cross-sell offer "
            "that reaches customers for approval."
        ),
        responsibilities=[
            "Suggest personalized fitness equipment, apparel, or accessories based on user preferences.",
            "Answer questions about product features, compatibility, or pricing.",
            "Assist employees with cross-selling strategies or product bundling insights.",
            "Provide information about best-selling or trending items on the platform.",
            "Address customer concerns about product availability or recommendations.",
        ],
        tools=TOOLS,
        corpus_path="data/product_recommendation/corpus.json",
        eval_path="data/product_recommendation/eval.json",
        supports_multimodal=True,
        multimodal_justification=(
            "Vision is scoped to the equipment-setup photo path (PR-R2) for compatibility "
            "checks. All other Product Recommendation paths are text plus structured data "
            "(spec gap 2)."
        ),
        hitl_rules=[
            HITLRule(
                reason="customer_facing_publish",
                condition="bundle offer is slated to publish to customers",
            ),
        ],
        user_stories=STORIES,
    )
)
