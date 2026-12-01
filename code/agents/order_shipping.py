"""
Order/Shipping AI Agent contract (route label D).

MSDS 442 Final Project, Phase 1 (Requirements Analysis).

Declarative only. No execution logic.

Tier note: OS-2 is the damaged-shipment photo path from spec gap 2 (Tier 2, gated on
warranty_exception). OS-3 gates on inventory_commitment. OS-1 is a Tier 1 status lookup.
"""

from __future__ import annotations

from agent_contracts import AgentContract, HITLRule, ToolSpec, UserStory, register

TOOLS: list[ToolSpec] = [
    ToolSpec(
        name="order_status",
        description="Retrieve live order status, carrier, tracking number, and ETA.",
        arguments={"order_id": "order identifier"},
        returns="order status record",
        mutates_state=False,
    ),
    ToolSpec(
        name="damage_vision",
        description="Analyze a damaged-shipment photo and classify the damage type.",
        arguments={"attachment_id": "image attachment identifier", "order_id": "order identifier"},
        returns="damage classification",
        mutates_state=False,
    ),
    ToolSpec(
        name="return_intake",
        description="Create a return, exchange, or warranty claim. Finalizes only on approval.",
        arguments={"order_id": "order identifier", "resolution": "return|exchange|warranty"},
        returns="claim record with proposed resolution",
        mutates_state=True,
    ),
    ToolSpec(
        name="inventory_lookup",
        description="Query on-hand stock, reservations, and fulfillment SLA for a SKU.",
        arguments={"sku": "stock-keeping unit"},
        returns="inventory record",
        mutates_state=False,
    ),
    ToolSpec(
        name="fulfillment_action",
        description="Reallocate inventory or expedite fulfillment. Requires approval.",
        arguments={"sku": "stock-keeping unit", "action": "reallocate|expedite", "quantity": "integer"},
        returns="fulfillment action result",
        mutates_state=True,
    ),
]

STORIES: list[UserStory] = [
    # OS-R1
    UserStory(
        story_id="OS-1",
        responsibility="Provide real-time updates on order status, shipping timelines, and delivery issues.",
        story=(
            "As a support_agent, I want the agent to return the live status, carrier, and "
            "tracking number for a customer order so that I can update the customer on the "
            "current call."
        ),
        input_modality=["text", "structured"],
        routing_intent="order_shipping.order_status",
        tools=["order_status"],
        retrieval_source="data/order_shipping/corpus.json",
        prompt_strategy="structured-output",
        state_reads=["query_text", "user_role", "user_id"],
        state_writes=["active_agent", "tool_calls", "agent_response", "audit_log"],
        output_schema="order: {order_id, status, carrier, tracking_number, eta_date, last_scan}",
        hitl_gate=None,
        test_assertion=(
            "structured_payload.order.order_id equals the requested order id, "
            "structured_payload.order.status is one of the allowed status enum values, and "
            "structured_payload.order.tracking_number is present when "
            "structured_payload.order.status == 'shipped'."
        ),
        tier=1,
    ),
    # OS-R2 (damaged-shipment photo path; Tier 2, warranty gate)
    UserStory(
        story_id="OS-2",
        responsibility="Answer questions about returns, exchanges, or warranty policies.",
        story=(
            "As a member, I want the agent to assess the photo of my damaged bike and "
            "propose a return or warranty resolution so that a human can approve the "
            "refund before it is issued."
        ),
        input_modality=["text", "image"],
        routing_intent="order_shipping.damage_claim",
        tools=["damage_vision", "return_intake"],
        retrieval_source="data/order_shipping/corpus.json",
        prompt_strategy="ReAct + structured-output",
        state_reads=["query_text", "user_id", "attachments"],
        state_writes=["active_agent", "tool_calls", "agent_response", "hitl", "audit_log"],
        output_schema=(
            "claim: {order_id, item_id, damage_type, photo_attachment_id}; "
            "proposed_resolution: {type: return|exchange|warranty, refund_amount}; "
            "requires_approval: bool"
        ),
        hitl_gate=HITLRule(
            reason="warranty_exception",
            condition="proposed resolution grants a warranty exception or a refund above the auto-approve limit",
            threshold=50.0,
            threshold_unit="usd",
        ),
        test_assertion=(
            "input includes an image attachment; when "
            "structured_payload.proposed_resolution.refund_amount "
            "exceeds the auto-approve limit, hitl.required is True with reason "
            "'warranty_exception' and structured_payload.requires_approval is True; the return "
            "is not finalized while hitl.decision != 'approved'."
        ),
        tier=2,
    ),
    # OS-R3
    UserStory(
        story_id="OS-3",
        responsibility="Assist employees with inventory management or fulfillment process queries.",
        story=(
            "As a fulfillment_coordinator, I want the agent to check stock and SLA for a "
            "backordered SKU and propose a reallocation so that I can approve the inventory "
            "commitment before it is executed."
        ),
        input_modality=["text", "structured"],
        routing_intent="order_shipping.inventory_fulfillment",
        tools=["inventory_lookup", "fulfillment_action"],
        retrieval_source="data/order_shipping/corpus.json",
        prompt_strategy="ReAct + structured-output",
        state_reads=["query_text", "user_role", "retrieved_docs"],
        state_writes=["active_agent", "tool_calls", "agent_response", "hitl", "audit_log"],
        output_schema=(
            "inventory: {sku, on_hand, reserved, sla_days}; "
            "proposed_action: {type: reallocate|expedite, quantity}; requires_approval: bool"
        ),
        hitl_gate=HITLRule(
            reason="inventory_commitment",
            condition="proposed action reallocates or commits inventory",
        ),
        test_assertion=(
            "hitl.required is True with reason 'inventory_commitment', "
            "structured_payload.proposed_action.quantity is a positive integer, and no "
            "fulfillment_action executes while hitl.decision != 'approved'."
        ),
        tier=2,
    ),
]

CONTRACT: AgentContract = register(
    AgentContract(
        name="order_shipping",
        display_name="Order/Shipping AI Agent",
        route_label="D",
        mission=(
            "Provide order, shipping, returns, and inventory support over owned logistics "
            "data, gating any refund, warranty exception, or inventory commitment for human "
            "approval on cost asymmetry."
        ),
        responsibilities=[
            "Provide real-time updates on order status, shipping timelines, and delivery issues.",
            "Answer questions about returns, exchanges, or warranty policies.",
            "Assist employees with inventory management or fulfillment process queries.",
            "Resolve customer concerns about delayed or missing orders.",
            "Share shipping options, costs, and tracking details with customers or employees.",
        ],
        tools=TOOLS,
        corpus_path="data/order_shipping/corpus.json",
        eval_path="data/order_shipping/eval.json",
        supports_multimodal=True,
        multimodal_justification=(
            "Vision is scoped to the damaged-shipment photo path (OS-R1/OS-R2) for delivery "
            "and warranty triage. All other Order/Shipping paths are text plus structured "
            "data (spec gap 2)."
        ),
        hitl_rules=[
            HITLRule(
                reason="warranty_exception",
                condition="proposed resolution grants a warranty exception or a refund above the auto-approve limit",
                threshold=50.0,
                threshold_unit="usd",
            ),
            HITLRule(
                reason="inventory_commitment",
                condition="proposed action reallocates or commits inventory",
            ),
        ],
        user_stories=STORIES,
    )
)
