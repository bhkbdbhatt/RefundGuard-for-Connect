# Launch readiness

"Launch" here means **showing the instrument to a design partner**, not processing real
refunds. The venture is parked (`ideas/refundguard-connect/roast.md`); the gate only
becomes a production dependency after the 10-call validation in
`docs/VALIDATION.md` clears. This document separates the two so nobody mistakes a
clean local demo for a deployable money path.

## Readiness gates

| Area | Gate | Status | Evidence |
|---|---|---|---|
| Correctness | Policy rule order and expected-loss math covered by tests | **Green** | 68 tests (`tests/test_policy.py`) |
| Correctness | Every verdict is idempotent on `contact_id:request_id` | **Green** | `test_idempotent_allow_replays_without_duplicate_decision` |
| Correctness | Restart rehydrates ledger, queue, and tokens from the audit log | **Green** | `test_state_rehydrates_from_audit_after_restart` |
| Evidence | Chain detects edit, reorder, and tail truncation | **Green** | `tests/test_audit.py::SignedHeadTests` |
| Security | Input caps, generic 500s, security headers, CSP nonce | **Green** | `tests/test_server.py` |
| Security | Slack route fails closed without a signing secret | **Green** | `test_slack_route_fails_closed_without_signing_secret` |
| Security | Approver identity is not client-asserted on the demo path | **Green** | `test_resolve_ignores_client_asserted_actor` |
| Security | Production auth, TLS, rate limits, WORM anchor | **Red â€” by design** | `docs/SECURITY.md` accepted risks |
| Accessibility | Keyboard, ARIA live regions, focus-visible, contrast, reduced motion | **Green** | dashboard markup + headless render |
| Performance | 46-row ledger / 18-card queue render with clean console | **Green** | headless Chrome smoke |
| Operations | Health endpoint, audit verify, metrics contract | **Green** | `GET /health`, `/api/metrics`, `/api/audit/verify` |
| Docs | Policy spec, deploy port, security model, validation kit | **Green** | `docs/` |

A red row is a deliberate scope boundary, not a bug. Do not turn it green by
deploying the demo server unchanged.

## Staged rollout

### Stage 0 â€” local walkthrough (current)

Audience: you and one colleague. Run `python -m refundguard demo`, then the server.
Success: the seven scenarios produce the expected verbs and `verify` stays green.

### Stage 1 â€” recorded demo for a design partner

Run the same build on a call. Do not hand over a URL. Success: the partner can explain
the evidence property back to you in their own words.

### Stage 2 â€” shadow mode (the first real deployment)

This is the recommended path and it is deliberately boring:

1. Wire `intercept.process` into the Connect flow **after** the refund already
   executed, as an observer. The flow ignores the returned verb.
2. Compare `ALLOW` / `ESCALATE` / `DENY` against what the human actually did.
3. Track disagreement rate. Tune the policy pack, not the code.
4. Success gate: two weeks with no unexpected `ALLOW` on a request a supervisor would
   have blocked, and a disagreement rate you can explain case by case.

No money is gated. No approval queue is live. If the gate is wrong, nothing breaks.

### Stage 3 â€” gated pilot with a kill switch

Only after Stage 2 clears:

1. Put `EXECUTE` behind a flag per tenant (`GATE_MODE=shadow|enforce`).
2. Wire `PAUSE` to the Slack approval path and `BLOCK` to fail-closed.
3. Cap exposure with a low `max_auto_amount_cents` and a daily auto-approved dollar
   ceiling enforced outside the policy pack.
4. Flip one tenant at a time. Keep shadow mode running in parallel for comparison.

### Stage 4 â€” broader rollout

5% â†’ 25% â†’ 50% â†’ 100% of the pilot tenant's refund volume, with the thresholds below.
Clean up the `GATE_MODE` flag when it has been at 100% for two weeks.

## Rollout decision thresholds

Evaluate at each stage against the shadow baseline:

| Signal | Advance | Hold and investigate | Roll back |
|---|---|---|---|
| Gate error rate | within 10% of baseline | 10â€“100% above | >2Ã— baseline |
| Gate p95 latency | within 20% of baseline | 20â€“50% above | >50% above |
| `EXECUTE` on a would-block case | zero | one, explained | more than one |
| Approval median latency | at or below SLA | above SLA but falling | above 2Ã— SLA |
| Chain verification | green | one failed run, investigated | any confirmed tamper |

Error budget: treat the gate as an availability SLO of **99.9% fail-closed**. If the
gate cannot answer, the flow blocks; blocked refunds are the budget burn. Above 20%
budget consumed, hold the rollout. At exhaustion, freeze feature work and fix
availability first.

## Rollback plan

There is no schema migration to undo; rollback is configuration plus a restart.

| Trigger | Action | Time |
|---|---|---|
| Wrong `EXECUTE` | Set `GATE_MODE=shadow` (flow stops honoring the verb) | < 1 min |
| Gate errors / latency | Disable the Connect invocation; flow falls back to human approval | < 5 min |
| Suspected token leak | Rotate `REFUNDGUARD_SECRET`; all outstanding tokens become invalid | < 5 min |
| Suspected audit tampering | Stop writes, preserve the file + `.head`, verify offline, restore from WORM copy | < 15 min |
| Bad code release | Redeploy the previous artifact; audit log is append-only and forward-compatible | < 10 min |

Never truncate `var/audit.jsonl` to "fix" state. Rotate to a new file (and anchor it)
instead; the old file is the evidence.

## Monitoring and alerts

Minimum dashboard:

- `decision.verdict` by verdict, per tenant.
- `approval.latency_seconds` p50/p95 against SLA.
- `approval.expired` â€” approvals that died unanswered.
- `gate.error` â€” every failure means a refund is stalled. **Page on this.**
- `audit.verify_failed` â€” **page immediately.**

Suggested alert rules:

| Alert | Condition |
|---|---|
| Gate unavailable | 5xx rate > 1% for 5 min, or p95 > 2s for 5 min |
| Fail-closed storm | blocked decisions > 3Ã— baseline for 15 min |
| Approval SLA breach | p95 approval latency > SLA for 30 min |
| Chain failure | any `audit.verify` failure in production |
| Queue age | oldest pending approval older than the SLA |

## First-hour checklist after any deploy

- [ ] `GET /health` returns `200` and `ok: true`.
- [ ] `GET /api/audit/verify` returns `ok: true`.
- [ ] Error rate and p95 latency match baseline.
- [ ] One manual end-to-end decision: `EXECUTE`, one `PAUSE` resolved, one `BLOCK`.
- [ ] New audit record visible in the ledger with a 64-char hash.
- [ ] Logs flowing; no secrets or PII in log lines.
- [ ] Rollback path (flag flip) tested or confirmed reachable.

## What must be true before real money moves

All of `docs/SECURITY.md` â†’ "Before a production pilot", plus:

- [ ] DynamoDB store implemented with conditional writes (`docs/DEPLOY.md`).
- [ ] Signed audit head shipped to WORM storage on a schedule.
- [ ] Fail-closed behavior demonstrated by taking the gate down on purpose.
- [ ] Approver role enforced from verified identity, not a display field.
- [ ] Retention and deletion policy for customer PII, with a tested deletion path.
- [ ] On-call owner named, with the rollback table above in their runbook.

