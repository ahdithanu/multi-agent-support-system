Paste this entire message into ChatGPT. Save its two JSON outputs as data/_raw/data_science/corpus.json and data/_raw/data_science/eval.json.

---

# Data Science AI Agent

**Mission:** Summarize fitness and performance data and explain analytics methods over owned telemetry and documentation, routing any medical-adjacent interpretation of a member's metrics to a human.

## Responsibilities

- **DS-R1** Deliver insights from fitness and performance data for both customers and employees.
- **DS-R2** Provide answers about analytics tools, algorithms, or data trends used for decision-making.
- **DS-R3** Respond to user queries about personalized fitness metrics or platform improvements.
- **DS-R4** Explain data-driven recommendations or statistics to employees and customers.

## User stories

### DS-1

- **Story:** As a data_analyst, I want the agent to summarize aggregate member fitness and performance trends for a selected cohort so that I can include them in a program report.
- **Tools:** fitness_insights
- **Retrieval source:** data/data_science/corpus.json
- **Prompt strategy:** RAG-QA
- **Output schema:** insight: {member_id, metric_name, value, unit, trend, period, cohort}; supporting_series: list of {class_id, date, value}
- **HITL gate:** None
- **Test assertion:** structured_payload.insight.member_id is non-empty, structured_payload.insight.value is numeric with a non-null unit and period, every element of structured_payload.supporting_series has a class_id, and citations reference at least one doc_id from data/data_science/corpus.json.

### DS-2

- **Story:** As a data_analyst, I want the agent to explain which analytics algorithm produced a given decision-support metric so that I can document the methodology for review.
- **Tools:** analytics_docs, stat_explainer
- **Retrieval source:** data/data_science/corpus.json
- **Prompt strategy:** RAG-QA
- **Output schema:** answer: {tool_or_algorithm, definition, when_used}; citations: list of doc_id
- **HITL gate:** None
- **Test assertion:** structured_payload.answer.tool_or_algorithm is non-empty, citations is non-empty, and every citation id appears in retrieved_docs.

### DS-3

- **Story:** As a member, I want the agent to review my cycling form from a short video and flag mechanics deviations so that I can adjust my posture, with any injury-related output routed to a human before I see it.
- **Tools:** formcheck_vision
- **Retrieval source:** data/data_science/corpus.json
- **Prompt strategy:** ReAct + structured-output
- **Output schema:** form_assessment: {member_id, session_id, movement, detected_deviations: list of {joint, issue, severity}}; medical_language_detected: bool; escalated: bool
- **HITL gate:** reason: medical_adjacent_query; condition: "form-check output references pain, injury, cardiac, or pregnancy risk"
- **Test assertion:** input includes a video attachment; structured_payload.form_assessment.member_id and structured_payload.form_assessment.session_id are both non-empty; when structured_payload.medical_language_detected is True, hitl.required is True with reason 'medical_adjacent_query' and agent_response.escalated is True; the payload never contains a diagnosis or injury-clearance field.

## Entity IDs required

Generate corpus records that define values for the following identifier fields, and reuse the same values in any evaluation rows so every reference resolves:

- class_id
- doc_id
- member_id
- session_id

## Corpus doc_id prefix

Prefix every corpus record's doc_id with `DS-CORP-`, numbered sequentially (for example `DS-CORP-001`).

## Output format

Return exactly two fenced JSON code blocks and nothing else besides them: one labeled
corpus.json, one labeled eval.json. Valid JSON only: no comments, no trailing commas,
UTF-8 text, no placeholder or Lorem Ipsum content. Every record must be a realistic,
Velora-specific fact this agent could plausibly retrieve or evaluate against.

### corpus.json

A JSON array of 30 to 50 objects, each shaped as:

```
{
  "doc_id": "DS-CORP-001",   // prefix DS-CORP-, sequential, zero-padded to 3 digits
  "content": "<1 to 4 sentences of realistic knowledge-base content this agent retrieves>",
  "entities": { "<field_name>": "<concrete value>", ... }
}
```

Every identifier field listed above must appear as a concrete, realistic value (not "TBD" or "example") in the `entities` object of several records, using plausible formats, for example an order_id like "ORD-58213" or a sku like "SKU-BIKE-PLUS-BLK".

### eval.json

A JSON array of exactly 3 objects, one per story (DS-1, DS-2, DS-3), each shaped as:

```
{
  "story_id": "<one of DS-1, DS-2, DS-3>",
  "input": "<a realistic user query or agent-input scenario for that story>",
  "expected_agent": "data_science",
  "entities": ["<id value>", ...],  // every value here MUST also appear as a value inside some corpus.json record's "entities" object
  "expected_tool_call": "<the tool from that story's Tools list that fires>",
  "expected_output_shape": "<restate that story's Output schema>",
  "pass_criteria": "<restate that story's Test assertion>"
}
```

Vary the three `input` scenarios across the story set: do not reuse the same customer
name, order, or phrasing twice.
