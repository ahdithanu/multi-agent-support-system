Paste this entire message into ChatGPT. Save its two JSON outputs as data/_raw/order_shipping/corpus.json and data/_raw/order_shipping/eval.json.

---

# Order/Shipping AI Agent

**Mission:** Provide order, shipping, returns, and inventory support over owned logistics data, gating any refund, warranty exception, or inventory commitment for human approval on cost asymmetry.

## Responsibilities

- **OS-R1** Provide real-time updates on order status, shipping timelines, and delivery issues.
- **OS-R2** Answer questions about returns, exchanges, or warranty policies.
- **OS-R3** Assist employees with inventory management or fulfillment process queries.
- **OS-R4** Resolve customer concerns about delayed or missing orders.
- **OS-R5** Share shipping options, costs, and tracking details with customers or employees.

## User stories

### OS-1

- **Story:** As a support_agent, I want the agent to return the live status, carrier, and tracking number for a customer order so that I can update the customer on the current call.
- **Tools:** order_status
- **Retrieval source:** data/order_shipping/corpus.json
- **Prompt strategy:** structured-output
- **Output schema:** order: {order_id, status, carrier, tracking_number, eta_date, last_scan}
- **HITL gate:** None
- **Test assertion:** structured_payload.order.order_id equals the requested order id, structured_payload.order.status is one of the allowed status enum values, and structured_payload.order.tracking_number is present when structured_payload.order.status == 'shipped'.

### OS-2

- **Story:** As a member, I want the agent to assess the photo of my damaged bike and propose a return or warranty resolution so that a human can approve the refund before it is issued.
- **Tools:** damage_vision, return_intake
- **Retrieval source:** data/order_shipping/corpus.json
- **Prompt strategy:** ReAct + structured-output
- **Output schema:** claim: {order_id, item_id, damage_type, photo_attachment_id}; proposed_resolution: {type: return|exchange|warranty, refund_amount}; requires_approval: bool
- **HITL gate:** reason: warranty_exception; condition: "proposed resolution grants a warranty exception or a refund above the auto-approve limit"; threshold: 50.0 usd
- **Test assertion:** input includes an image attachment; when structured_payload.proposed_resolution.refund_amount exceeds the auto-approve limit, hitl.required is True with reason 'warranty_exception' and structured_payload.requires_approval is True; the return is not finalized while hitl.decision != 'approved'.

### OS-3

- **Story:** As a fulfillment_coordinator, I want the agent to check stock and SLA for a backordered SKU and propose a reallocation so that I can approve the inventory commitment before it is executed.
- **Tools:** inventory_lookup, fulfillment_action
- **Retrieval source:** data/order_shipping/corpus.json
- **Prompt strategy:** ReAct + structured-output
- **Output schema:** inventory: {sku, on_hand, reserved, sla_days}; proposed_action: {type: reallocate|expedite, quantity}; requires_approval: bool
- **HITL gate:** reason: inventory_commitment; condition: "proposed action reallocates or commits inventory"
- **Test assertion:** hitl.required is True with reason 'inventory_commitment', structured_payload.proposed_action.quantity is a positive integer, and no fulfillment_action executes while hitl.decision != 'approved'.

## Entity IDs required

Generate corpus records that define values for the following identifier fields, and reuse the same values in any evaluation rows so every reference resolves:

- item_id
- order_id
- photo_attachment_id
- sku
- tracking_number

## Corpus doc_id prefix

Prefix every corpus record's doc_id with `OS-CORP-`, numbered sequentially (for example `OS-CORP-001`).

## Output format

Return exactly two fenced JSON code blocks and nothing else besides them: one labeled
corpus.json, one labeled eval.json. Valid JSON only: no comments, no trailing commas,
UTF-8 text, no placeholder or Lorem Ipsum content. Every record must be a realistic,
Velora-specific fact this agent could plausibly retrieve or evaluate against.

### corpus.json

A JSON array of 30 to 50 objects, each shaped as:

```
{
  "doc_id": "OS-CORP-001",   // prefix OS-CORP-, sequential, zero-padded to 3 digits
  "content": "<1 to 4 sentences of realistic knowledge-base content this agent retrieves>",
  "entities": { "<field_name>": "<concrete value>", ... }
}
```

Every identifier field listed above must appear as a concrete, realistic value (not "TBD" or "example") in the `entities` object of several records, using plausible formats, for example an order_id like "ORD-58213" or a sku like "SKU-BIKE-PLUS-BLK".

### eval.json

A JSON array of exactly 3 objects, one per story (OS-1, OS-2, OS-3), each shaped as:

```
{
  "story_id": "<one of OS-1, OS-2, OS-3>",
  "input": "<a realistic user query or agent-input scenario for that story>",
  "expected_agent": "order_shipping",
  "entities": ["<id value>", ...],  // every value here MUST also appear as a value inside some corpus.json record's "entities" object
  "expected_tool_call": "<the tool from that story's Tools list that fires>",
  "expected_output_shape": "<restate that story's Output schema>",
  "pass_criteria": "<restate that story's Test assertion>"
}
```

Vary the three `input` scenarios across the story set: do not reuse the same customer
name, order, or phrasing twice.
