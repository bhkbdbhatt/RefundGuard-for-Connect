# ADR-006: Stdlib-only, in-process reference store

## Status
Accepted

## Date
2026-12-09

## Context

The repository exists to answer one question: will a finance or risk lead pay for an
audit-grade refund gate? That question is answered by conversations, not by
infrastructure. Every dependency and every deployed service added before the answer
is a cost paid on a bet that has not been placed.

At the same time, the audit logic has to be real enough to demonstrate and test. A
mock proves nothing about hash chains or token verification.

## Decision

- **Standard library only** (`dependencies = []`, Python >= 3.10). Clone and run:
  no virtualenv, no package install, no container.
- **`MemoryStore` is the reference implementation** of the store interface. It keeps
  decisions and approvals in process and rebuilds them from `var/audit.jsonl` on
  start, so a restart keeps its state and the log stays the source of truth.
- **Single process, single writer.** `AuditLog` serializes appends with a lock;
  nothing coordinates across processes.
- The store interface is the port boundary. `docs/DEPLOY.md` maps it to a DynamoDB
  single table with conditional writes.

## Alternatives Considered

### FastAPI/Flask + SQLite
- Pros: familiar, batteries included, easier multi-process reads.
- Cons: installs, migrations, and a dependency surface for a demo that already works
  on `http.server`; SQLite still does not solve multi-writer audit integrity.
- Rejected for v0.

### DynamoDB now
- Pros: the real target, conditional writes, durability.
- Cons: credentials, an AWS account, and an untested path before validation. The
  roast explicitly cut the deployed stack.
- Deferred: documented port, not a shipped claim.

### A message queue / event bus for audit writes
- Pros: decouples writers, natural append pipeline.
- Cons: another moving part and a new failure mode (accepted-but-not-written) for a
  single-operator demo.
- Rejected: the naive synchronous append is obviously correct, and that is the point.

## Consequences

- Anyone can run the demo, the tests, and `verify` on a laptop with no setup.
- Restart reconstruction means the audit log is authoritative; deleting it resets
  the demo, which is documented behaviour.
- The in-process store cannot be scaled horizontally. Multi-worker deployment
  requires the DynamoDB adapter, and the locally signed head must move to WORM
  storage at the same time (`docs/DEPLOY.md`).
- No third-party supply chain to audit, which matters for a security product.
- Cost: web serving, templating, and validation are hand-written. Acceptable at this
  size; revisit only if the surface grows.
