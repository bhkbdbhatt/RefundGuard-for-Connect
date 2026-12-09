# ADR-001: The hash-chained audit log is the product

## Status
Accepted

## Date
2026-12-09

## Context

RefundGuard gates refunds that move real money. The buyer is finance and risk, not
the contact-centre operator. Their question is not "did the system work?" but "show
me why every dollar left, and prove nobody edited the record afterwards."

A plain logfile cannot answer the second half. Rows can be edited, deleted, or
reordered and the file still reads as a plausible logfile. The durable asset in this
idea is therefore the **audit format plus the policy corpus**, not the gate UI. The
gate is the feature the evidence trail requires.

## Decision

Every decision, escalation, and resolution is appended to a JSON Lines log. Each
record commits to its predecessor:

```
hash = SHA-256(canonical(seq, ts, prev_hash, type, payload))
```

- `canonical()` is `json.dumps` with sorted keys, no whitespace, UTF-8. Hashing a
  platform-dependent serialization would make the chain unverifiable across hosts.
- `seq` starts at 1 and must increase by exactly one; `prev_hash` of the first
  record is 64 zeros (`GENESIS`).
- `verify()` walks the file, recomputes each hash, and reports the first `seq` where
  the sequence, link, or payload no longer matches.
- The log is append-only by construction: `AuditLog` has no update or delete API.

## Alternatives Considered

### A plain structured logfile (JSONL or CloudWatch)
- Pros: trivial, familiar to operations, already searchable.
- Cons: no evidence property. An edit is indistinguishable from the original.
- Rejected: it fails the one requirement the product is sold on.

### An audit table in the application database
- Pros: transactional, queryable, easy retention policy.
- Cons: rows are mutable; privileged users can rewrite history. Database audit
  extensions record *that* a row changed, not a tamper-evident chain.
- Rejected for the decision record. A database can still store an exported chain.

### A Merkle tree or transparency log (e.g. Trillian-style)
- Pros: efficient inclusion/consistency proofs, natural multi-writer story.
- Cons: significant machinery before a single customer has validated the problem.
- Deferred: revisit if the audit format becomes a multi-tenant product.

## Consequences

- The audit is exportable and independently verifiable: `python -m refundguard verify`.
- Removing a record, reordering two, or editing a past payload fails verification at
  that point, which is demonstrable in a sales call.
- The chain alone cannot see deleted **suffix** records - a consistent prefix still
  verifies. That gap is closed separately in [ADR-002](ADR-002-signed-head-anchor.md).
- Because the format is the moat, the core stays closed source
  ([ADR-007](ADR-007-minimal-build-scope.md)).
- Cost: every write is serialized through one lock, and the log grows without bound
  until a retention/export policy exists.
