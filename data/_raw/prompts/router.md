Paste this entire message into ChatGPT. Save its two JSON outputs as data/_raw/router/routing_train.json and data/_raw/router/routing_eval.json.

---

# Router

Five specialist agents receive routed queries. Their names, missions, and the line that distinguishes each from the others:

## Business/Marketing AI Agent

- **Mission:** Answer marketing and campaign questions and draft content strategy over Velora-owned marketing data, escalating anything customer-facing for approval and declining competitor analysis that requires licensed third-party data.
- **Distinguishes:** Route here for marketing campaigns, promotions, segmentation, ROI, content strategy, and brand performance; not a customer's own order or account.

## Data Science AI Agent

- **Mission:** Summarize fitness and performance data and explain analytics methods over owned telemetry and documentation, routing any medical-adjacent interpretation of a member's metrics to a human.
- **Distinguishes:** Route here for fitness and performance data insights, analytics methods, personalized metrics, and form-check video, not for purchases or shipping.

## Membership/Fraud Detection AI Agent

- **Mission:** Resolve account, authentication, benefits, and secure-payment questions over owned account data, proposing protective actions for approval and routing dispute adjudication to a human under Reg E and card-network liability.
- **Distinguishes:** Route here for account security, login and verification, membership and benefits, secure payment, and billing disputes.

## Order/Shipping AI Agent

- **Mission:** Provide order, shipping, returns, and inventory support over owned logistics data, gating any refund, warranty exception, or inventory commitment for human approval on cost asymmetry.
- **Distinguishes:** Route here for order status, shipping, tracking, returns, warranty, and inventory or fulfillment questions.

## Product Recommendation AI Agent

- **Mission:** Recommend products and answer feature, compatibility, and availability questions over owned catalog and preference data, gating any cross-sell offer that reaches customers for approval.
- **Distinguishes:** Route here for product recommendations, features, compatibility, availability, and cross-sell bundles, not for the status of an order already placed.

## Output format

Return exactly two fenced JSON code blocks and nothing else besides them: one labeled
routing_train.json, one labeled routing_eval.json. Valid JSON only: no comments, no
trailing commas, UTF-8 text.

### routing_train.json

A JSON array of 40 to 60 objects, each shaped as:

```
{
  "query": "<a realistic member or employee message>",
  "expected_agent": "<one of: business_marketing, data_science, membership_fraud, order_shipping, product_recommendation>",
  "secondary": []   // other agent names this query also touches; non-empty ONLY for
                     // deliberately ambiguous multi-intent queries
}
```

At least 6 of these rows must carry a non-empty `secondary`, representing genuinely
ambiguous multi-intent queries. Example: "my bike arrived damaged and I want my money
back" is primarily order_shipping (damage claim) but also touches membership_fraud
(refund dispute), so `expected_agent` is `"order_shipping"` and `secondary` is
`["membership_fraud"]`. Invent several distinct ambiguous scenarios like this across
different agent pairs, not five variations of the same one. Vary phrasing, member versus
employee voice, and directness across all rows.

### routing_eval.json

A JSON array of 15 to 20 objects in the same shape as routing_train.json, held out from
the training set, with at least 2 multi-intent examples.
