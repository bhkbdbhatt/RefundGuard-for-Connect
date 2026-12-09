# RefundGuard for Connect

**One-liner:** For contact-center and CX operations leaders at B2C companies running Amazon Connect, RefundGuard is a policy decision layer that decides in real time whether an AI (or human) agent may issue a refund, credit, or cancellation — and escalates anything over threshold to a human approver — instead of fully manual handling or a one-off Lambda plus a spreadsheet of informal rules.

**Date captured:** 2026-12-09

---

## Raw description (verbatim)

> Every e-commerce, travel, telecom, and SaaS contact center wants AI to issue refunds, credits, and subscription cancellations automatically. However, finance and legal teams block full automation because they fear AI hallucinating payouts or exceeding policy limits. Because setting approval rules is the main bottleneck to deploying autonomous agents, a plug-and-play policy layer applies to almost every B2C company using Amazon Connect.
>
> How It Works
>
> • Policy Rules Engine. Contact center managers define simple thresholds in a no-code UI (e.g., auto-approve refunds under $50 if customer tenure > 6 months; require supervisor sign-off for anything higher).
> • Real-Time Interception. Before an autonomous agent or human agent triggers a refund API call, the plugin evaluates the customer's history, sentiment, and request amount against those rules.
> • Instant Escalation Card. If a request breaches a threshold, it pauses the action and pushes a one-click Approve / Reject card directly into a supervisor's workspace or Slack/Teams channel.
>
> Low-Code Architecture (4 Services)
>
> 1. Amazon Connect Step-by-Step Guides. Provides the no-code agent and supervisor UI forms for exception approvals.
> 2. Amazon DynamoDB. Stores the configurable refund thresholds, customer tier rules, and audit logs.
> 3. AWS Lambda. A lightweight (<150 lines of Python/Node.js) validation function invoked inside the Amazon Connect Flow right before payment execution.
> 4. Amazon EventBridge. Routes approval requests to Slack, Microsoft Teams, or Amazon Connect Cases when human sign-off is triggered.

---

## Status

- Phase 0 (capture): complete
- Phase 1 (divergent expansion): complete — 6 variations explored
- Phase 2 (converge + three roast rounds): complete
- Phase 3 (one-pager + verdict): complete — see `roast.md`
- Outcome: **PARK**; minimal audit build implemented as a validation instrument
