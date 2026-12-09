# ADR-005: Assign the approver identity server-side on the demo path

## Status
Accepted

## Date
2026-12-09

## Context

The audit trail's value depends on the actor field being trustworthy. "Who approved
this refund?" is the first question in any dispute, and it is the field most easily
poisoned.

The demo resolve endpoint (`POST /api/approvals/{id}/resolve`) originally accepted an
`actor` from the request body. On a loopback demo that is convenient, but it makes
the evidence self-attested: the caller writes their own name into the permanent
record. Anyone who can reach the endpoint can approve a refund as "finance-director".

## Decision

The demo resolve endpoint **ignores any client-supplied `actor`** and records
`local-demo`. The Slack path takes the identity from the verified interaction instead,
because that payload is authenticated by `X-Slack-Signature`
([ADR-004](ADR-004-slack-fail-closed.md)).

The rule generalizes: **identity is derived from an authenticated channel, never from
a field the caller can set.** The audit record is evidence, so it must not accept the
subject's own claim about who they are.

## Alternatives Considered

### Trust the body `actor` field
- Pros: lets a demo show different names; one less constant.
- Cons: forgeable, and it trains the wrong habit into the product.
- Rejected.

### Require real authentication in the demo
- Pros: closest to production.
- Cons: SSO, session handling, and role checks are exactly the scope this build
  excludes (`docs/LAUNCH.md`).
- Deferred: production requires SSO at the edge plus a role check server-side.

### Omit the actor entirely on the demo path
- Pros: nothing false is recorded.
- Cons: an approval with no actor is worse evidence than one labelled as a local
  demo action, and it breaks the ledger's readability.
- Rejected: `local-demo` is honest about what happened.

## Consequences

- The exported audit cannot be made to say a named person approved something on the
  demo path.
- Anyone reviewing the evidence sees `local-demo`, which correctly signals "this was
  not a real approval".
- Production identity must come from the verified Slack payload or an IdP; the body
  must not regain an `actor` field.
- `required_role` is displayed but not enforced in the demo; that gap is listed in
  `docs/SECURITY.md`.
