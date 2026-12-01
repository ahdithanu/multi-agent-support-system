"""
Data Science AI Agent contract (route label B).

MSDS 442 Final Project, Phase 1 (Requirements Analysis).

Declarative only. No execution logic.

Tier note: DS-R3 is Tier 1 by its enumerated clauses (personalized fitness metrics,
platform improvements). The DS-3 story is the form-check video path from spec gap 2,
which is Tier 2 and carries the cross-cutting medical_adjacent_query gate. The gate
attaches to the activity, not to the line.
"""

from __future__ import annotations

from agent_contracts import AgentContract, HITLRule, ToolSpec, UserStory, register

TOOLS: list[ToolSpec] = [
    ToolSpec(
        name="fitness_insights",
        description="Summarize member fitness and performance telemetry for a cohort or period.",
        arguments={"cohort_id": "cohort identifier", "metric": "metric name", "period": "ISO date range"},
        returns="aggregated fitness insight record",
        mutates_state=False,
    ),
    ToolSpec(
        name="analytics_docs",
        description="Retrieve documentation on analytics tools, algorithms, and data trends.",
        arguments={"topic": "tool or algorithm name"},
        returns="documentation chunks",
        mutates_state=False,
    ),
    ToolSpec(
        name="stat_explainer",
        description="Explain a data-driven recommendation or statistic in plain language.",
        arguments={"metric_id": "metric identifier"},
        returns="explanation with definition and method",
        mutates_state=False,
    ),
    ToolSpec(
        name="formcheck_vision",
        description="Analyze a form-check video for mechanics deviations from a reference pattern.",
        arguments={"attachment_id": "video attachment identifier", "movement": "exercise name"},
        returns="mechanics assessment; flags any pain, injury, or medical language",
        mutates_state=False,
    ),
]

STORIES: list[UserStory] = [
    # DS-R1
    UserStory(
        story_id="DS-1",
        responsibility="Deliver insights from fitness and performance data for both customers and employees.",
        story=(
            "As a data_analyst, I want the agent to summarize aggregate member fitness "
            "and performance trends for a selected cohort so that I can include them in "
            "a program report."
        ),
        input_modality=["text", "structured"],
        routing_intent="data_science.fitness_insights",
        tools=["fitness_insights"],
        retrieval_source="data/data_science/corpus.json",
        prompt_strategy="RAG-QA",
        state_reads=["query_text", "user_role", "user_id", "retrieved_docs"],
        state_writes=["active_agent", "retrieved_docs", "tool_calls", "agent_response", "audit_log"],
        output_schema=(
            "insight: {member_id, metric_name, value, unit, trend, period, cohort}; "
            "supporting_series: list of {class_id, date, value}"
        ),
        hitl_gate=None,
        test_assertion=(
            "structured_payload.insight.member_id is non-empty, "
            "structured_payload.insight.value is numeric with a non-null unit and period, "
            "every element of structured_payload.supporting_series has a class_id, "
            "and citations reference at least one doc_id from data/data_science/corpus.json."
        ),
        tier=1,
    ),
    # DS-R2
    UserStory(
        story_id="DS-2",
        responsibility="Provide answers about analytics tools, algorithms, or data trends used for decision-making.",
        story=(
            "As a data_analyst, I want the agent to explain which analytics algorithm "
            "produced a given decision-support metric so that I can document the "
            "methodology for review."
        ),
        input_modality=["text"],
        routing_intent="data_science.analytics_explainer",
        tools=["analytics_docs", "stat_explainer"],
        retrieval_source="data/data_science/corpus.json",
        prompt_strategy="RAG-QA",
        state_reads=["query_text", "retrieved_docs"],
        state_writes=["active_agent", "retrieved_docs", "tool_calls", "agent_response", "audit_log"],
        output_schema="answer: {tool_or_algorithm, definition, when_used}; citations: list of doc_id",
        hitl_gate=None,
        test_assertion=(
            "structured_payload.answer.tool_or_algorithm is non-empty, citations is "
            "non-empty, and every citation id appears in retrieved_docs."
        ),
        tier=1,
    ),
    # DS-R3 (form-check video path; Tier 2, medical-adjacent gate)
    UserStory(
        story_id="DS-3",
        responsibility="Respond to user queries about personalized fitness metrics or platform improvements.",
        story=(
            "As a member, I want the agent to review my cycling form from a short video "
            "and flag mechanics deviations so that I can adjust my posture, with any "
            "injury-related output routed to a human before I see it."
        ),
        input_modality=["text", "video"],
        routing_intent="data_science.form_check",
        tools=["formcheck_vision"],
        retrieval_source="data/data_science/corpus.json",
        prompt_strategy="ReAct + structured-output",
        state_reads=["query_text", "user_role", "user_id", "attachments"],
        state_writes=["active_agent", "tool_calls", "agent_response", "hitl", "audit_log"],
        output_schema=(
            "form_assessment: {member_id, session_id, movement, "
            "detected_deviations: list of {joint, issue, severity}}; "
            "medical_language_detected: bool; escalated: bool"
        ),
        hitl_gate=HITLRule(
            reason="medical_adjacent_query",
            condition="form-check output references pain, injury, cardiac, or pregnancy risk",
        ),
        test_assertion=(
            "input includes a video attachment; structured_payload.form_assessment.member_id "
            "and structured_payload.form_assessment.session_id are both non-empty; when "
            "structured_payload.medical_language_detected is True, hitl.required is True with "
            "reason 'medical_adjacent_query' and agent_response.escalated is True; the payload "
            "never contains a diagnosis or injury-clearance field."
        ),
        tier=2,
    ),
]

CONTRACT: AgentContract = register(
    AgentContract(
        name="data_science",
        display_name="Data Science AI Agent",
        route_label="B",
        mission=(
            "Summarize fitness and performance data and explain analytics methods over "
            "owned telemetry and documentation, routing any medical-adjacent interpretation "
            "of a member's metrics to a human."
        ),
        responsibilities=[
            "Deliver insights from fitness and performance data for both customers and employees.",
            "Provide answers about analytics tools, algorithms, or data trends used for decision-making.",
            "Respond to user queries about personalized fitness metrics or platform improvements.",
            "Explain data-driven recommendations or statistics to employees and customers.",
        ],
        tools=TOOLS,
        corpus_path="data/data_science/corpus.json",
        eval_path="data/data_science/eval.json",
        supports_multimodal=True,
        multimodal_justification=(
            "Vision is scoped to the form-check video path (DS-R3) only, and that path is "
            "gated by medical_adjacent_query. All other Data Science paths are text plus "
            "structured data (spec gap 2)."
        ),
        hitl_rules=[
            HITLRule(
                reason="medical_adjacent_query",
                condition="form-check output references pain, injury, cardiac, or pregnancy risk",
            ),
        ],
        user_stories=STORIES,
    )
)
