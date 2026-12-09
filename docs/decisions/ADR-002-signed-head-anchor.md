# ADR-002: Detect tail truncation with an HMAC-signed head

## Status
Accepted

## Date
2026-12-09

## Context

The hash chain in [ADR-001](ADR-001-hash-chained-audit.md) proves that no record
*before* a known head changed. It cannot notice that the last N records were removed:
the remaining prefix is internally consistent and verifies cleanly. That is the
cheapest attack on an audit trail, and it is the one an auditor will try first.

A real fix anchors the head somewhere the writer cannot rewrite (S3 Object Lock, a
separate account, a timestamping service). Version 0 has no AWS account and no
deployment, so the anchor has to live next to the log for now.

## Decision

When `AuditLog` is constructed with a `secret`, it maintains a sidecar head at
`<path>.head`:

```json
{"seq": 101, "hash": "<head hash>", "mac": "HMAC-SHA256(secret, \"seq:hash\")"}
```

- The MAC uses `hmac.compare_digest` on read, so a forged head is rejected.
- `append()` refuses to write when the file and head disagree. A damaged trail is
  never extended with fresh, "clean-looking" records.
- Anchor writes are `tmp` + `os.replace` under the audit lock, so a crash cannot
  leave a half-written head.
- `verify()` compares the file's last `seq`/`hash` to the head and reports tampering.
  With no head present it reports "unanchored history" rather than passing silently.

## Alternatives Considered

### Chain only, no head
- Pros: one file, nothing else to manage.
- Cons: undetectable suffix deletion.
- Rejected: this is the exact failure mode the product claims to solve.

### Rely on file permissions / OS audit
- Pros: no code, and filesystem ACLs are real.
- Cons: not evidence for a third party. Whoever can write the log usually owns the
  machine, and the ACL story does not survive export.
- Rejected as the primary control.

### Anchor off-box now (S3 Object Lock / KMS)
- Pros: actually tamper-proof against a local attacker.
- Cons: adds credentials, network failure modes, and an untested AWS path before the
  idea is validated.
- Deferred: `docs/DEPLOY.md` maps the head to WORM storage; that is the production
  requirement.

## Consequences

- Deleting the last line, replacing the file, or forging the anchor is detected, and
  there are regression tests for all three.
- **The head is on the same disk, so it is tamper-evident, not tamper-proof.** An
  attacker with write access can rewrite both files consistently. This is recorded
  as an accepted demo risk in `docs/SECURITY.md`.
- Deleting `<log>.head` downgrades verification to "unanchored history". The honest
  production answer is an off-box copy that makes deletion visible ("head exists, log
  is shorter") and authoritative.
- Records written before a secret was configured are unanchored history; the first
  anchored append establishes trust on first use.
