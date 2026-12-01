# Requirement 2: User Stories

The fifteen user stories below, three per agent, were selected against three criteria. First, testability: each story carries a pass or fail assertion written against a named field or value in the agent response, so the Requirement 3 evaluation suite can score it directly. Second, role diversity: the stories are written across all six user roles defined in the state schema (member, marketing specialist, data analyst, support agent, fulfillment coordinator, and trust and safety analyst), because the specification serves both customers and employees. Third, tier coverage: the set spans all three automation tiers from Requirement 1, including the four vision paths and the gated and escalated activities, so the document represents the full automation profile rather than only its automatable core. Every story quotes the verbatim responsibility line it maps to and is rendered from the agent registry in code/agents/, which keeps this document and the Phase 2 contracts in step.

## A. Business/Marketing AI Agent

**Mission.** Answer marketing and campaign questions and draft content strategy over Velora-owned marketing data, escalating anything customer-facing for approval and declining competitor analysis that requires licensed third-party data.

| Story ID | Responsibility (R-ID and text) | User Story | Input modality | Tier | HITL |
|---|---|---|---|---|---|
| BM-1 | BM-R1: Provide insights into ongoing marketing campaigns, promotions, and discounts. | As a marketing_specialist, I want to retrieve the current status, discount percentage, and end date of every active promotion so that I can answer customer campaign questions without opening the marketing console. | text, structured | 1 | no |
| BM-2 | BM-R4: Suggest content strategies based on customer preferences and historical data. | As a marketing_specialist, I want the agent to draft a segment-targeted content strategy from customer preferences and historical engagement so that I can review and approve it before it is published. | text, structured | 2 | customer_facing_publish |
| BM-3 | BM-R5: Resolve questions about brand performance or competitor analysis. | As a data_analyst, I want the agent to return current brand-performance metrics such as NPS and owned-channel sentiment so that I can brief the team, while competitor-analysis requests are declined for lack of licensed data. | text, structured | 1 | no |

These three stories span the agent's automation profile. BM-1 exercises deterministic campaign retrieval, the agent's Tier 1 core, while BM-2 covers the Tier 2 content-strategy path where a customer-facing draft must clear approval before publication. BM-3 handles the compound brand-performance line by answering from owned sentiment data and declining the competitor-analysis clause that would require licensed third-party data.

## B. Data Science AI Agent

**Mission.** Summarize fitness and performance data and explain analytics methods over owned telemetry and documentation, routing any medical-adjacent interpretation of a member's metrics to a human.

| Story ID | Responsibility (R-ID and text) | User Story | Input modality | Tier | HITL |
|---|---|---|---|---|---|
| DS-1 | DS-R1: Deliver insights from fitness and performance data for both customers and employees. | As a data_analyst, I want the agent to summarize aggregate member fitness and performance trends for a selected cohort so that I can include them in a program report. | text, structured | 1 | no |
| DS-2 | DS-R2: Provide answers about analytics tools, algorithms, or data trends used for decision-making. | As a data_analyst, I want the agent to explain which analytics algorithm produced a given decision-support metric so that I can document the methodology for review. | text | 1 | no |
| DS-3 | DS-R3: Respond to user queries about personalized fitness metrics or platform improvements. | As a member, I want the agent to review my cycling form from a short video and flag mechanics deviations so that I can adjust my posture, with any injury-related output routed to a human before I see it. | text, video | 2 | medical_adjacent_query |

The selection separates the agent's retrieval work from its one gated path. DS-1 and DS-2 are Tier 1 retrieval and explanation over owned telemetry and analytics documentation, the bulk of what this agent does. DS-3 isolates the form-check video path, the only Data Science responsibility that requires vision and the only one that carries a medical-adjacent gate.

## C. Membership/Fraud Detection AI Agent

**Mission.** Resolve account, authentication, benefits, and secure-payment questions over owned account data, proposing protective actions for approval and routing dispute adjudication to a human under Reg E and card-network liability.

| Story ID | Responsibility (R-ID and text) | User Story | Input modality | Tier | HITL |
|---|---|---|---|---|---|
| MF-1 | MF-R1: Address user concerns about suspicious account activity or unauthorized usage. | As a trust_safety_analyst, I want the agent to compile suspicious-activity signals for a flagged account and propose a lockdown so that I can approve or reject the action before it takes effect. | text, structured | 2 | account_lockdown |
| MF-2 | MF-R2: Assist with password resets, account verification, and membership renewal questions. | As a member, I want the agent to read the error screenshot from my failed login and return the specific cause and reset steps so that I can regain access to my account. | text, image | 1 | no |
| MF-3 | MF-R3: Guide customers through secure payment processes or dispute resolution. | As a member, I want the agent to capture the details of my billing dispute and route it to a human reviewer so that a qualified adjudicator, not the agent, decides the chargeback. | text, structured | 3 | dispute_adjudication |

These stories cover the agent's full risk gradient. MF-1 proposes an account lockdown behind a cost-asymmetry gate, MF-2 resolves an authentication failure from an error screenshot without touching credentials, and MF-3 demonstrates the required boundary on dispute adjudication by capturing the dispute and routing it to a human. Together they show automation, gated action, and mandatory escalation on a single agent.

## D. Order/Shipping AI Agent

**Mission.** Provide order, shipping, returns, and inventory support over owned logistics data, gating any refund, warranty exception, or inventory commitment for human approval on cost asymmetry.

| Story ID | Responsibility (R-ID and text) | User Story | Input modality | Tier | HITL |
|---|---|---|---|---|---|
| OS-1 | OS-R1: Provide real-time updates on order status, shipping timelines, and delivery issues. | As a support_agent, I want the agent to return the live status, carrier, and tracking number for a customer order so that I can update the customer on the current call. | text, structured | 1 | no |
| OS-2 | OS-R2: Answer questions about returns, exchanges, or warranty policies. | As a member, I want the agent to assess the photo of my damaged bike and propose a return or warranty resolution so that a human can approve the refund before it is issued. | text, image | 2 | warranty_exception |
| OS-3 | OS-R3: Assist employees with inventory management or fulfillment process queries. | As a fulfillment_coordinator, I want the agent to check stock and SLA for a backordered SKU and propose a reallocation so that I can approve the inventory commitment before it is executed. | text, structured | 2 | inventory_commitment |

The three stories move from read-only retrieval to committing actions. OS-1 is a Tier 1 status lookup, OS-2 assesses a damaged-shipment photo and proposes a warranty resolution behind a refund gate, and OS-3 proposes an inventory commitment for a fulfillment coordinator to approve. This mirrors the agent's split between information delivery and actions that spend money or inventory.

## E. Product Recommendation AI Agent

**Mission.** Recommend products and answer feature, compatibility, and availability questions over owned catalog and preference data, gating any cross-sell offer that reaches customers for approval.

| Story ID | Responsibility (R-ID and text) | User Story | Input modality | Tier | HITL |
|---|---|---|---|---|---|
| PR-1 | PR-R1: Suggest personalized fitness equipment, apparel, or accessories based on user preferences. | As a member, I want the agent to recommend accessories matched to my equipment and workout history so that I can find relevant add-ons without browsing the full catalog. | text, structured | 1 | no |
| PR-2 | PR-R2: Answer questions about product features, compatibility, or pricing. | As a member, I want the agent to check the photo of my equipment setup and confirm whether a given accessory is compatible so that I can order the correct part. | text, image | 1 | no |
| PR-3 | PR-R3: Assist employees with cross-selling strategies or product bundling insights. | As a marketing_specialist, I want the agent to assemble a cross-sell bundle with its margin and target segment so that I can approve it before it is published to the storefront. | text, structured | 2 | customer_facing_publish |

The selection covers recommendation, compatibility, and cross-sell. PR-1 generates personalized recommendations from owned preference and catalog data, PR-2 uses the equipment-setup photo path to answer a compatibility question and stays Tier 1 and ungated, and PR-3 gates a cross-sell bundle because the offer reaches customers. Vision appears only where a photo changes the answer.

## Coverage summary

Of the fifteen stories, 8 are Tier 1, 6 are Tier 2, and 1 is Tier 3, the last being an escalation whose tested behavior is routing to human review rather than adjudication. 7 stories carry a human-in-the-loop gate, well above the four required, and 4 carry a non-text input modality, one for each vision path identified in spec gap 2 (damaged-shipment photo, equipment-setup photo, form-check video, and error screenshot).

Fifteen stories cannot cover all twenty-three responsibility lines. The following 8 lines remain unmapped:

- **BM-R2** Answer inquiries about customer segmentation, lead generation, and campaign effectiveness.
- **BM-R3** Assist employees with analytics on marketing ROI and engagement metrics.
- **DS-R4** Explain data-driven recommendations or statistics to employees and customers.
- **MF-R4** Answer inquiries related to member benefits, tier upgrades, or loyalty programs.
- **OS-R4** Resolve customer concerns about delayed or missing orders.
- **OS-R5** Share shipping options, costs, and tracking details with customers or employees.
- **PR-R4** Provide information about best-selling or trending items on the platform.
- **PR-R5** Address customer concerns about product availability or recommendations.

These are deferred, not excluded. Each is a Tier 1 or Tier 2 variant of a responsibility already represented on its agent (segmentation and ROI reporting on Business/Marketing, recommendation explanation on Data Science, benefits lookup on Membership/Fraud, missing-order resolution and shipping options on Order/Shipping, and trend and availability lookups on Product Recommendation), and each can be added in Phase 2 without new schema. Stating the gap plainly is preferable to padding the set with stories that repeat activities already covered.
