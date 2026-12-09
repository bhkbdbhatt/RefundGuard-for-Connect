# Deployment port

The local implementation is intentionally storage-agnostic. This document maps each
piece to AWS and names the one interface you must implement before a real deploy.

> Scope note: this is a *port*, not a shipped stack. Nothing here has been run against
> a live AWS account. Treat it as an implementation checklist, not a claim.

## Mapping

| Local | AWS |
|---|---|
| `intercept.process` | Lambda invoked synchronously from the Amazon Connect flow, immediately before the refund API call |
| `MemoryStore` | DynamoDB single table (schema below) |
| `AuditLog` (JSONL) | DynamoDB append + periodic export to S3 with Object Lock (WORM) for retention. The local signed head (`<path>.head`) maps to shipping `AUDIT/HEAD` to WORM storage on a schedule. |
| `LogNotifier` | EventBridge rule → Lambda → Slack / Teams webhook, or Amazon Connect Cases |
| `tokens` secret | Secrets Manager (never an env var in production) |
| `server.py` routes | API Gateway (HTTP API) for Slack interactivity only |
| dashboard | Not deployed. The supervisor UI is Slack. |

## DynamoDB single table

`pk` (S) and `sk` (S), on-demand capacity, PITR on.

| Item | pk | sk | Notes |
|---|---|---|---|
| Decision | `DEC#<decision_id>` | `META` | Full decision payload (replay source) |
| Decision ledger | `DECISION` | `%012d` seq | Denormalised copy for ordered, paginated reads |
| Idempotency | `IDEM#<contact_id>:<request_id>` | `META` | `attribute_not_exists(pk)` put → exactly-once; stores `decision_id` + `seq` |
| Approval | `APR#<approval_id>` | `META` | Status, token expiry, resolver |
| Audit record | `AUDIT` | `%012d` seq | Hash-chained payload |
| Audit head | `AUDIT` | `HEAD` | `seq` + `prev_hash` |

### Store interface to implement

`refundguard/store.py` defines the surface. Implement it against DynamoDB:

```python
record_decision(decision) -> audit_record
find_decision(idempotency_key) -> Decision | None   # every verdict, not just ESCALATE
list_decisions(decision=None, limit=50, before=None, after=None)
    -> (page, total, next_before)                    # newest first, seq-ordered
create_approval(approval) -> Approval     # idempotent on idempotency_key
get_approval(approval_id) -> Approval | None
find_approval_by_key(idempotency_key) -> Approval | None
list_pending(now=None) -> list[Approval]
resolve(approval_id, decision, actor, token, now=None) -> Approval
counts(now=None) -> dict                  # dashboard metrics
```

Three details that are easy to get wrong:

- **Idempotency covers `ALLOW` and `DENY`, not only `ESCALATE`.** A retried
  `EXECUTE` must not refund twice; a retried `BLOCK` must not write a second audit
  record for the same request. The local reference store had this bug and the
  regression test is `test_idempotent_allow_replays_without_duplicate_decision`.
- **The ledger read is seq-ordered.** `DECISION/%012d` exists because `DEC#<id>` is
  hash-keyed and cannot answer "newest 50, before seq X" without a GSI. Either write
  the ledger item in the same write path, or add a GSI partitioned on
  `kind = DECISION` and sorted on `seq`. Do not scan `AUDIT` and filter on `type`
  at request time.
- `counts()` must compute `pending` from **unexpired** approvals so the queue and
  the metric agree, and report expired ones separately (`expired`).

### Hash-chain concurrency and the signed head

The chain head is a single item, so appends serialize on it:

1. Read `AUDIT/HEAD` → `(seq, prev_hash)`.
2. Build the record with `seq + 1` and the recomputed hash.
3. Write the record with `ConditionExpression: attribute_not_exists(pk)`.
4. Update `HEAD` with `ConditionExpression: seq = :expected_seq`.
5. On `ConditionalCheckFailedException`, retry from step 1.

This is correct but contended under high write rates. If refund volume is high, batch
audit appends per contact or shard the chain and cross-link shard heads. Do not shard
until you have measured — a chain with one head is much easier to explain to an auditor.

A hash chain alone cannot detect deleted *suffix* records: the remaining prefix is
still internally consistent. The local `AuditLog` therefore keeps an HMAC-signed head
(`<path>.head`) and refuses to append when the log does not match it. Port that idea:
write the head to WORM storage (S3 Object Lock, or a separate account) on a schedule,
and alert on any verification mismatch. Same-disk anchors are tamper-evident, not
tamper-proof.

### Approval lifetime

Approval tokens expire at the policy pack's `escalation.sla_minutes`, not a fixed day.
A refund authorization that outlives the SLA is a stale authorization. Keep the same
rule in the deployed resolver and show the countdown in the approval UI.

Bind the token to the **approval id**, not the refund request id, and do not store the
token in the audit item. If the resolution worker needs the capability after a restart,
recompute it from `(approval_id, expires_at, secret)`. An audit export should never
grant the ability to approve a refund.

## Fail-closed, explicitly

If the Lambda errors, times out, or the table is unavailable, the Connect flow must
**not** execute the refund. Return `BLOCK` and route to a human queue.

This is a business decision disguised as an engineering one, and it is the one an
operator will ask about at 3 AM:

- Fail-**closed**: no money moves when the gate is down. Refunds stall; customers get
  angry; nobody gets fired for an overpayment.
- Fail-**open**: money moves ungated during an outage. This is how you lose the
  contract and, possibly, the company.

Ship fail-closed. Say so out loud in the sales call. It is a feature.

## Slack

- Create the app, enable Interactivity, point the request URL at API Gateway.
- Set `REFUNDGUARD_SLACK_SIGNING_SECRET` (preferred) or pass
  `--slack-signing-secret`. **The route is disabled (`503`) when it is unset** — an
  unverified approval endpoint is worse than no endpoint.
- Verify `X-Slack-Signature` on every request (`tokens.verify_slack_signature`).
- 3-second ack: respond 200 immediately, do the resolve asynchronously if it is slow.
- Button value carries `approval_id|token`. Tokens expire; a stale click returns 403
  and should render "expired, request again" rather than failing silently.

## Observability

Emit, at minimum:

- `decision.verdict` (count by ALLOW / ESCALATE / DENY)
- `approval.latency_seconds` (created → resolved)
- `approval.expired` (pending past SLA)
- `gate.error` (any Lambda failure; page on this, because it means refunds are stalled)

The metric that sells the product is `approval.latency_seconds` trending down while
`decision.verdict{DENY}` stays flat. That is "more autonomy without more risk," in one
chart.

## Cost sketch (rough, us-east-1)

For 100k decisions/month: Lambda is negligible, DynamoDB on-demand is single-digit
dollars, API Gateway is a few dollars. The infrastructure is not the cost. The audit
retention policy and the human approval SLA are the cost. Price accordingly.
