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
