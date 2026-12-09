# ADR-003: Bind approval tokens to `approval_id`, expire at the policy SLA, keep them out of the audit

## Status
Accepted

## Date
2026-12-09

## Context

An approval is a capability: whoever holds the token can authorize the refund. Three
properties matter, and an earlier pass got all three subtly wrong.

1. **Scope.** The first implementation signed `request_id:expiry`. Two escalation
   attempts for the same refund request can produce two approvals with the same
   `request_id`, so a token minted for one could resolve the other.
2. **Lifetime.** The default was 24 hours. A stale refund authorization is a
   liability: the customer's situation, the policy version, and the approver's
   authority may all have changed.
3. **Exposure.** The token was serialized into the `approval_requested` audit
   record. `/audit/export` is a read path, so exporting evidence also exported the
   ability to approve a pending refund.

## Decision

- **Token = `"{expiry}.{HMAC-SHA256(secret, \"{approval_id}:{expiry}\")}"`.** The
  signed subject is `approval_id`, never `request_id`.
- **Expiry follows policy**: `escalation.sla_minutes` from the active pack (15
  minutes in `policies/ecommerce-refund.v1.json`), with 1440 minutes as the fallback
  when a pack omits it. `intercept._approval_ttl` is the single conversion point.
- **Tokens never reach the audit log.** `Approval.to_audit_dict()` removes the
  `token` field before append. On restart the store recomputes the capability from
  `(approval_id, expires_at, secret)`, so signed approvals still work and stay
  single-use.
- **Single use is enforced by state**, not by the token: a second resolve returns
  `409`; a forged or expired token returns `403`.
- Verification uses `hmac.compare_digest`, and expiry is checked before the MAC.

## Alternatives Considered

### Sign `request_id` (the original)
- Pros: convenient - the flow already has the request id.
- Cons: approvals are not one-to-one with requests; a token could cross approvals.
- Rejected: a capability must name exactly the object it authorizes.

### Store a hash of the token in the record for "traceability"
- Pros: the audit shows a token existed.
- Cons: no evidentiary value, and a weak secret plus a hash is still a credential
  dump waiting to happen. The audit should record *that* an approval was issued and
  resolved, not the capability itself.
- Rejected: `approval_id`, actor, and timestamps are the evidence.

### Long-lived tokens with revocation
- Pros: fewer expired-approval complaints.
- Cons: needs a revocation store and a reason to exist; the refund SLA is minutes,
  not days.
- Rejected for v0: expiry is the simpler, safer revocation mechanism.

## Consequences

- Exporting the audit no longer grants approval rights, which is the property the
  product is sold on.
- Rotating `REFUNDGUARD_SECRET` invalidates every outstanding approval. That is the
  intended emergency lever, and it is documented in `docs/SECURITY.md`.
- An approval that outlives its SLA cannot be used; the operator must re-run the
  request. This is a deliberate UX cost.
- Records written before this change may still contain a token in the
  `approval_requested` payload; rotation makes it inert.
