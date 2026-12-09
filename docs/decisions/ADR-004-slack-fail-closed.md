# ADR-004: Fail closed on the Slack route without a signing secret

## Status
Accepted

## Date
2026-12-09

## Context

`POST /slack/actions` is the production-shaped way to approve a refund: a supervisor
clicks a button in a Slack card and the gate resolves the approval. It is
unauthenticated HTTP unless the request signature is checked. Slack signs each
interaction with `X-Slack-Signature` over `v0:{timestamp}:{body}`.

The dangerous version of this endpoint is the friendly one: accept unsigned requests
in development "just for now", and ship it. An unsigned approval endpoint lets anyone
who can reach it move money while the audit trail records a plausible supervisor.

## Decision

- If no signing secret is configured, the route returns **`503 Service Unavailable`**
  with "slack integration is not configured". It does not process the request.
- If a secret is configured, every request must carry a valid
  `X-Slack-Signature` and a timestamp within 300 seconds; otherwise **`401`**, and
  nothing is resolved.
- Signature comparison uses `hmac.compare_digest`.
- The secret comes from `REFUNDGUARD_SLACK_SIGNING_SECRET` or
  `--slack-signing-secret`. There is no built-in default: a demo secret shipped in
  the repo is the same as no secret.

## Alternatives Considered

### Allow unsigned requests when a `--dev` flag is set
- Pros: easy local testing.
- Cons: flags leak into deployments; the failure is silent and expensive.
- Rejected: the local demo already has a loopback resolve endpoint. The Slack route
  has no reason to work without a secret.

### Ship a default signing secret so the demo "works out of the box"
- Pros: fewer setup steps.
- Cons: a public default secret is not a secret; every deployment would accept
  signatures anyone can produce.
- Rejected.

### Rely on network placement (only Slack's IPs can reach it)
- Pros: defence in depth, and worth doing at the edge.
- Cons: IP allowlists are not authentication and break on egress changes.
- Rejected as the primary control; still reasonable in front of it.

## Consequences

- The demo's Slack integration is off by default. That is intentional: an
  unconfigured integration must be visibly absent, not quietly insecure.
- Local approval testing goes through `POST /api/approvals/{id}/resolve`, which is
  loopback-bound and documented as a demo affordance.
- Production still needs replay protection beyond the timestamp window and a
  rate limiter at the edge; see `docs/SECURITY.md`.
