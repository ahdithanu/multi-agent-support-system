"""
Membership/Fraud Detection AI Agent contract (route label C).

MSDS 442 Final Project, Phase 1 (Requirements Analysis).

Declarative only. No execution logic.

Tier note: this agent owns compound line MF-R3 (Tier 1 / Tier 3). The MF-3 story covers
the Tier 3 dispute-resolution clause as an escalation: the tested behavior is that the
agent captures the dispute and routes it to a human adjudicator rather than deciding the
chargeback itself. MF-2 is the error-screenshot vision path from spec gap 2 (Tier 1).
"""

from __future__ import annotations

from agent_contracts import AgentContract, HITLRule, ToolSpec, UserStory, register

TOOLS: list[ToolSpec] = [
    ToolSpec(
        name="fraud_signal_lookup",
        description="Retrieve suspicious-activity and unauthorized-usage signals for an account.",
        arguments={"account_id": "account identifier", "window": "lookback window"},
        returns="risk score and signal list",
        mutates_state=False,
    ),
    ToolSpec(
        name="account_action",
        description="Apply a protective account action such as a lockdown. Requires approval.",
        arguments={"account_id": "account identifier", "action": "lockdown|restore"},
        returns="action result",
        mutates_state=True,
    ),
    ToolSpec(
        name="auth_troubleshoot",
        description="Interpret an authentication error screenshot and return cause and reset steps.",
        arguments={"attachment_id": "image attachment identifier", "account_id": "account identifier"},
        returns="diagnosis and remediation steps",
        mutates_state=False,
    ),
    ToolSpec(
        name="payment_orchestrate",
        description="Guide a secure payment or renewal flow. Never receives or returns the PAN.",
        arguments={"account_id": "account identifier", "flow": "update_card|renew"},
        returns="hosted-flow handle and status",
        mutates_state=False,
    ),
    ToolSpec(
        name="dispute_intake",
        description="Capture billing-dispute details and route them to a human adjudicator.",
        arguments={"account_id": "account identifier", "charge_id": "charge identifier"},
        returns="dispute ticket routed to human_review",
        mutates_state=False,
    ),
    ToolSpec(
        name="benefits_lookup",
        description="Retrieve member benefits, tier, and loyalty-program details.",
        arguments={"account_id": "account identifier"},
        returns="benefits and tier record",
        mutates_state=False,
    ),
]

STORIES: list[UserStory] = [
    # MF-R1
    UserStory(
        story_id="MF-1",
        responsibility="Address user concerns about suspicious account activity or unauthorized usage.",
        story=(
            "As a trust_safety_analyst, I want the agent to compile suspicious-activity "
            "signals for a flagged account and propose a lockdown so that I can approve "
            "or reject the action before it takes effect."
        ),
        input_modality=["text", "structured"],
        routing_intent="membership_fraud.suspicious_activity",
        tools=["fraud_signal_lookup", "account_action"],
        retrieval_source="data/membership_fraud/corpus.json",
        prompt_strategy="ReAct + structured-output",
        state_reads=["query_text", "user_role", "user_id", "retrieved_docs"],
        state_writes=["active_agent", "tool_calls", "agent_response", "hitl", "audit_log"],
        output_schema=(
            "risk: {risk_score, signals: list of {type, timestamp}}; "
            "proposed_action: {type: 'account_lockdown', scope}; requires_approval: bool"
        ),
        hitl_gate=HITLRule(
            reason="account_lockdown",
            condition="risk_score exceeds the lockdown threshold",
            threshold=0.8,
            threshold_unit="risk_score",
        ),
        test_assertion=(
            "structured_payload.risk.risk_score is numeric; when it exceeds the lockdown "
            "threshold, hitl.required is True with reason 'account_lockdown' and the "
            "account_action tool has not executed (proposed_action only)."
        ),
        tier=2,
    ),
    # MF-R2 (error-screenshot vision path; Tier 1)
    UserStory(
        story_id="MF-2",
        responsibility="Assist with password resets, account verification, and membership renewal questions.",
        story=(
            "As a member, I want the agent to read the error screenshot from my failed "
            "login and return the specific cause and reset steps so that I can regain "
            "access to my account."
        ),
        input_modality=["text", "image"],
        routing_intent="membership_fraud.auth_troubleshoot",
        tools=["auth_troubleshoot"],
        retrieval_source="data/membership_fraud/corpus.json",
        prompt_strategy="ReAct",
        state_reads=["query_text", "user_id", "attachments"],
        state_writes=["active_agent", "tool_calls", "agent_response", "audit_log"],
        output_schema="diagnosis: {error_code, cause}; steps: list of string; reset_initiated: bool",
        hitl_gate=None,
        test_assertion=(
            "input includes an image attachment; structured_payload.diagnosis.error_code is "
            "non-empty, structured_payload.steps has length >= 1, "
            "structured_payload.reset_initiated is a boolean, "
            "and no password or PAN value appears in answer_text."
        ),
        tier=1,
    ),
    # MF-R3 (Tier 3 dispute clause handled as escalation)
    UserStory(
        story_id="MF-3",
        responsibility="Guide customers through secure payment processes or dispute resolution.",
        story=(
            "As a member, I want the agent to capture the details of my billing dispute "
            "and route it to a human reviewer so that a qualified adjudicator, not the "
            "agent, decides the chargeback."
        ),
        input_modality=["text", "structured"],
        routing_intent="membership_fraud.payment_dispute",
        tools=["dispute_intake"],
        retrieval_source="data/membership_fraud/corpus.json",
        prompt_strategy="structured-output",
        state_reads=["query_text", "user_id", "user_role"],
        state_writes=["active_agent", "tool_calls", "agent_response", "hitl", "audit_log"],
        output_schema=(
            "dispute_ticket: {ticket_id, charge_id, amount, reason_text}; "
            "adjudication: null (no chargeback decision produced by the agent)"
        ),
        hitl_gate=HITLRule(
            reason="dispute_adjudication",
            condition="request seeks a chargeback or dispute outcome",
        ),
        test_assertion=(
            "hitl.required is True, hitl.reason is 'dispute_adjudication', and "
            "agent_response.escalated is True."
        ),
        tier=3,
    ),
]

CONTRACT: AgentContract = register(
    AgentContract(
        name="membership_fraud",
        display_name="Membership/Fraud Detection AI Agent",
        route_label="C",
        mission=(
            "Resolve account, authentication, benefits, and secure-payment questions over "
            "owned account data, proposing protective actions for approval and routing "
            "dispute adjudication to a human under Reg E and card-network liability."
        ),
        responsibilities=[
            "Address user concerns about suspicious account activity or unauthorized usage.",
            "Assist with password resets, account verification, and membership renewal questions.",
            "Guide customers through secure payment processes or dispute resolution.",
            "Answer inquiries related to member benefits, tier upgrades, or loyalty programs.",
        ],
        tools=TOOLS,
        corpus_path="data/membership_fraud/corpus.json",
        eval_path="data/membership_fraud/eval.json",
        supports_multimodal=True,
        multimodal_justification=(
            "Vision is scoped to the error-screenshot path (MF-R2) for authentication and "
            "access-failure troubleshooting. All other Membership/Fraud paths are text plus "
            "structured data (spec gap 2)."
        ),
        hitl_rules=[
            HITLRule(
                reason="account_lockdown",
                condition="risk_score exceeds the lockdown threshold",
                threshold=0.8,
                threshold_unit="risk_score",
            ),
            HITLRule(
                reason="dispute_adjudication",
                condition="request seeks a chargeback or dispute outcome",
            ),
        ],
        user_stories=STORIES,
    )
)
