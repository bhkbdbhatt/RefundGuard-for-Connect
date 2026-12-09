# Security model

This is the threat model for the **local demo instrument**, not a production service.
It says what is defended, what is deliberately not, and what must change before a
refund gate touches real money.

## Scope and trust boundary

| Asset | Where it lives | Why it matters |
|---|---|---|
| Refund decisions | `var/audit.jsonl`, in-memory ledger | The evidence trail; the product |
| Approval tokens | HMAC over `approval_id:expiry`, server secret | Authorize money movement |
| Customer profile | Refund event payload + audit records | PII (tenure, disputes, sentiment, contact id) |
| Policy pack | `policies/*.json` | Defines the loss envelope |

The only network boundary is the demo server, bound to `127.0.0.1` (loopback). That
bind is the authentication control: there is no login. Do not change it to `0.0.0.0`
without putting an authenticating proxy in front.

Data crosses the boundary at:

1. `POST /api/simulate` â€” an Amazon Connect event, shape-validated in `intercept.py`.
2. `POST /api/approvals/{id}/resolve` â€” a decision plus an approval token.
3. `POST /slack/actions` â€” a Slack interaction; HMAC-verified, **fail-closed**.
4. `GET /api/decisions`, `/api/pending`, `/api/metrics`, `/audit/export` â€” read paths.
5. The browser dashboard, which renders server data and holds approval tokens in memory.

## STRIDE pass

| Threat | Control in this build | Residual |
|---|---|---|
| **Spoofing** | Approval actions require an HMAC token bound to the **specific `approval_id`** and expiry. Slack requests require `X-Slack-Signature`; the route returns `503` when no secret is configured. The demo resolve endpoint assigns the actor server-side (`local-demo`) instead of trusting a body field. | No user authentication on the loopback demo. Production identity must come from the verified Slack payload (or your IdP), not the request body. |
| **Tampering** | SHA-256 hash chain over `(seq, ts, prev_hash, type, payload)`. With a secret, a MAC'd head (`var/audit.jsonl.head`) also detects tail truncation and wholesale rewrites. Appends refuse to run when the head does not match. | The head sits on the same disk as the log. An attacker with write access can rewrite both. Anchor the head off-box (S3 Object Lock, second account) for real evidence. |
| **Repudiation** | Every decision, escalation, and resolution is appended with timestamp, actor, and decision id. | Actors are unverified in the local demo; see Spoofing. |
| **Information disclosure** | Loopback bind, `Cache-Control: no-store`, generic `500` bodies with details only in server logs, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cross-Origin-*` isolation, CSP with a per-response nonce. | Approval tokens are returned to the dashboard by design. `/audit/export` exposes PII to any local process. |
| **Denial of service** | Request bodies capped at 1 MiB (`413` before the body is read); `limit` capped at 200; connections throttled only by the OS. | No application rate limiter. Fine on loopback; required at any shared boundary. |
| **Elevation of privilege** | No roles exist in the demo. Tokens are unguessable (SHA-256 HMAC) and single-use. Resolving twice returns `409`; a forged/expired token returns `403`. | The `required_role` field is displayed, not enforced. Production must check the approver's role from the IdP/Slack profile. |

## Controls a reviewer can verify

```bash
python -m unittest discover -s tests -t . -v      # 68 tests
python -m refundguard verify                       # chain + signed head
```

- Headers: open DevTools â†’ Network â†’ `/`, check `Content-Security-Policy`,
  `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`.
- Body cap: `POST /api/simulate` with `Content-Length: 1048577` returns `413`.
- Slack fail-closed: `POST /slack/actions` without a configured secret returns `503`;
  with a bad signature, `401`.
- Tamper detection: edit any line of `var/audit.jsonl`, run `verify`; the chain reports
  the first bad sequence. Delete the last line; the signed head reports a mismatch.

### Approval tokens

- A token is HMAC over `(approval_id, expiry)`. A token minted for one approval cannot
  resolve a different approval that happens to share a refund request id.
- Tokens are **never written to the audit log**. The audit is exportable evidence, not
  a credential dump. On restart the capability is recomputed from
  `(approval_id, expiry, secret)`, so signed approvals still work and stay single-use.
- Records written before this change may contain a now-invalid token in the
  `approval_requested` payload. Rotating `REFUNDGUARD_SECRET` invalidates every
  outstanding approval, including any such token.

## Accepted risks (demo only)

These are conscious trade-offs, not oversights. Each is a blocker for production.

| Accepted risk | Why it is acceptable here | Production requirement |
|---|---|---|
| Approval token delivered to the browser | The dashboard is the demo's approval surface | Token only inside the signed Slack interaction; never in a web response |
| No authentication / authorization | Loopback-only, single operator | SSO at the edge + role check server-side |
| No TLS / HSTS | `127.0.0.1` | TLS everywhere; HSTS; secure cookies if a session exists |
| No application rate limiting | Local, single user | Shared-store limiter at the edge (auth endpoints strictest) |
| PII in a plaintext local log | Synthetic demo data | Field-level minimization, encryption at rest, retention TTL, deletion path |
| Signed head on the same disk | Detects accidental edits and naive tampering | Head shipped to WORM storage / separate account on a schedule |
| Deleting `<log>.head` downgrades to "unanchored history" | A same-disk attacker can always rewrite both files; the head is tamper-evident, not tamper-proof | Off-box head makes deletion detectable ("head exists, log shorter"), and off-box copy is the authority |
| In-process store | Single-process demo | DynamoDB adapter with conditional writes (`docs/DEPLOY.md`) |
| `--secret` may appear in the process list | Demo default | Secrets Manager / env injection, never argv |

## Before a production pilot

1. Terminate TLS and authenticate at the edge; forward an identity, not a claim.
2. Enforce `required_role` from the verified identity before `resolve`.
3. Move the audit head off-box on a schedule and alert on verification failure.
4. Implement the DynamoDB store; keep conditional writes on every append.
5. Add rate limits and a per-approval attempt cap.
6. Classify and minimize PII; set retention and a working deletion path.
7. Run the dependency audit against a committed lockfile (the stdlib build has none;
   the AWS port will add dependencies).

Report a security issue privately to the repository owner; do not open a public issue.

