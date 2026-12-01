Paste this entire message into ChatGPT. Save its two JSON outputs as data/_raw/membership_fraud/corpus.json and data/_raw/membership_fraud/eval.json.

---

# Membership/Fraud Detection AI Agent

**Mission:** Resolve account, authentication, benefits, and secure-payment questions over owned account data, proposing protective actions for approval and routing dispute adjudication to a human under Reg E and card-network liability.

## Responsibilities

- **MF-R1** Address user concerns about suspicious account activity or unauthorized usage.
- **MF-R2** Assist with password resets, account verification, and membership renewal questions.
- **MF-R3** Guide customers through secure payment processes or dispute resolution.
- **MF-R4** Answer inquiries related to member benefits, tier upgrades, or loyalty programs.

## User stories

### MF-1

- **Story:** As a trust_safety_analyst, I want the agent to compile suspicious-activity signals for a flagged account and propose a lockdown so that I can approve or reject the action before it takes effect.
- **Tools:** fraud_signal_lookup, account_action
- **Retrieval source:** data/membership_fraud/corpus.json
- **Prompt strategy:** ReAct + structured-output
- **Output schema:** risk: {risk_score, signals: list of {type, timestamp}}; proposed_action: {type: 'account_lockdown', scope}; requires_approval: bool
- **HITL gate:** reason: account_lockdown; condition: "risk_score exceeds the lockdown threshold"; threshold: 0.8 risk_score
- **Test assertion:** structured_payload.risk.risk_score is numeric; when it exceeds the lockdown threshold, hitl.required is True with reason 'account_lockdown' and the account_action tool has not executed (proposed_action only).

### MF-2

- **Story:** As a member, I want the agent to read the error screenshot from my failed login and return the specific cause and reset steps so that I can regain access to my account.
- **Tools:** auth_troubleshoot
- **Retrieval source:** data/membership_fraud/corpus.json
- **Prompt strategy:** ReAct
- **Output schema:** diagnosis: {error_code, cause}; steps: list of string; reset_initiated: bool
- **HITL gate:** None
- **Test assertion:** input includes an image attachment; structured_payload.diagnosis.error_code is non-empty, structured_payload.steps has length >= 1, structured_payload.reset_initiated is a boolean, and no password or PAN value appears in answer_text.

### MF-3

- **Story:** As a member, I want the agent to capture the details of my billing dispute and route it to a human reviewer so that a qualified adjudicator, not the agent, decides the chargeback.
- **Tools:** dispute_intake
- **Retrieval source:** data/membership_fraud/corpus.json
- **Prompt strategy:** structured-output
- **Output schema:** dispute_ticket: {ticket_id, charge_id, amount, reason_text}; adjudication: null (no chargeback decision produced by the agent)
- **HITL gate:** reason: dispute_adjudication; condition: "request seeks a chargeback or dispute outcome"
- **Test assertion:** hitl.required is True, hitl.reason is 'dispute_adjudication', and agent_response.escalated is True.

## Entity IDs required

Generate corpus records that define values for the following identifier fields, and reuse the same values in any evaluation rows so every reference resolves:

- charge_id
- ticket_id

## Corpus doc_id prefix

Prefix every corpus record's doc_id with `MF-CORP-`, numbered sequentially (for example `MF-CORP-001`).

## Output format

Return exactly two fenced JSON code blocks and nothing else besides them: one labeled
corpus.json, one labeled eval.json. Valid JSON only: no comments, no trailing commas,
UTF-8 text, no placeholder or Lorem Ipsum content. Every record must be a realistic,
Velora-specific fact this agent could plausibly retrieve or evaluate against.

### corpus.json

A JSON array of 30 to 50 objects, each shaped as:

```
{
  "doc_id": "MF-CORP-001",   // prefix MF-CORP-, sequential, zero-padded to 3 digits
  "content": "<1 to 4 sentences of realistic knowledge-base content this agent retrieves>",
  "entities": { "<field_name>": "<concrete value>", ... }
}
```

Every identifier field listed above must appear as a concrete, realistic value (not "TBD" or "example") in the `entities` object of several records, using plausible formats, for example an order_id like "ORD-58213" or a sku like "SKU-BIKE-PLUS-BLK".

### eval.json

A JSON array of exactly 3 objects, one per story (MF-1, MF-2, MF-3), each shaped as:

```
{
  "story_id": "<one of MF-1, MF-2, MF-3>",
  "input": "<a realistic user query or agent-input scenario for that story>",
  "expected_agent": "membership_fraud",
  "entities": ["<id value>", ...],  // every value here MUST also appear as a value inside some corpus.json record's "entities" object
  "expected_tool_call": "<the tool from that story's Tools list that fires>",
  "expected_output_shape": "<restate that story's Output schema>",
  "pass_criteria": "<restate that story's Test assertion>"
}
```

Vary the three `input` scenarios across the story set: do not reuse the same customer
name, order, or phrasing twice.
