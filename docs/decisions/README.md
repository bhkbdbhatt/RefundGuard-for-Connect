# Decision records

Architecture decision records (ADRs) for choices that are expensive to reverse or
that a future contributor is likely to re-litigate. Each one records the context,
the decision, the alternatives that were rejected, and what the choice costs.

They describe the **local validation instrument**, not a production service. Where a
decision is a deliberate demo compromise, the ADR says so and points at the
production requirement.

| ADR | Decision | Status | Date |
|---|---|---|---|
| [001](ADR-001-hash-chained-audit.md) | The hash-chained audit log is the product | Accepted | 2026-12-09 |
| [002](ADR-002-signed-head-anchor.md) | Detect tail truncation with an HMAC-signed head | Accepted | 2026-12-09 |
| [003](ADR-003-approval-token-scope.md) | Bind approval tokens to `approval_id`, expire at the policy SLA, keep them out of the audit | Accepted | 2026-12-09 |
| [004](ADR-004-slack-fail-closed.md) | Fail closed on the Slack route without a signing secret | Accepted | 2026-12-09 |
| [005](ADR-005-server-assigned-actor.md) | Assign the approver identity server-side on the demo path | Accepted | 2026-12-09 |
| [006](ADR-006-stdlib-in-process-store.md) | Stdlib-only, in-process reference store | Accepted | 2026-12-09 |
| [007](ADR-007-minimal-build-scope.md) | Build the minimal instrument, not the platform | Accepted | 2026-12-09 |

## Adding a record

1. Copy the newest ADR as a template; increment the number.
2. Keep the sections: Status, Date, Context, Decision, Alternatives Considered,
   Consequences.
3. Add a row to the table above.
4. Never rewrite an accepted ADR to match new code. Write a new one and mark the old
   one `Superseded by ADR-0NN`.
