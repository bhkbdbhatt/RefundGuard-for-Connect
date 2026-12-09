# RefundGuard

**An audit-grade authorization gate for customer-ops refunds on Amazon Connect.**

Positioning, stated honestly: the product is the **evidence trail**. The gate is the
feature the evidence trail requires. Finance does not buy "AI may issue refunds"; it
buys *"here is why every dollar left the building, and here is proof nobody edited
the record."*

This repository is the **minimal build the roast allowed** â€” not the original
four-service pitch. It is a validation instrument, not a company yet.

---

## What is here

- **Expected-loss policy engine** â€” gates on risk-adjusted loss, not a dollar threshold.
- **Three verdicts** â€” `EXECUTE` (allow), `PAUSE` (human approval), `BLOCK` (hard limit).
- **Hash-chained audit log** â€” append-only; editing any past record breaks verification.
- **Signed, expiring, single-use approvals** â€” HMAC tokens; Slack-compatible Block Kit card.
- **Local demo server + dashboard** â€” approval queue, seq-ordered decision ledger with
  record hashes, and a read-only policy inspector. Run it on a laptop, no AWS account.
- **A seed policy pack** for e-commerce (`policies/ecommerce-refund.v1.json`).
- **The 10-call validation kit** (`docs/VALIDATION.md`) â€” the thing to do before writing more code.

## What this is deliberately *not*

| Not doing | Why |
|---|---|
| A no-code rules UI | Amazon Connect Step-by-Step Guides already ship forms. Rebuilding a worse version is the most expensive, least defensible part of the original pitch. |
| Open-source core | Undermines the only durable asset (audit format + policy corpus) and suppresses the willingness-to-pay signal. |
| A gate for *every* agent action | That is the v3 platform, not the wedge. |
| A deployed AWS stack | Written and tested locally first. Deployment is a documented port: `docs/DEPLOY.md`. Shipping untested infra is how demos die. |
| A "full automation" story | The value is *controlled* autonomy with an audit trail, not removing humans. |

---

## Quickstart

Requires Python 3.10+ and nothing else (standard library only).

```bash
# 1. Run the canned scenarios and verify the audit chain
python -m refundguard demo

# 2. Start the local demo server
python -m refundguard serve
#    -> http://127.0.0.1:8765

# 3. Verify an audit log at any time
python -m refundguard verify
python -m refundguard verify --audit var/audit.jsonl

# 4. Run the tests
python -m unittest discover -s tests -t . -v
```

The demo appends to `var/audit.jsonl` (append-only is the point). On start the store
rebuilds the decision ledger and approval queue from that log, so a restart keeps its
state. Each `demo` run uses fresh request ids; delete the audit file to start over.

## How a decision is made

```
refund request â”€â”€â–º risk multiplier â”€â”€â–º expected loss â”€â”€â–º rule order â”€â”€â–º verdict
```

1. `expected_loss = amount Ã— risk_multiplier`
2. Rules are evaluated in a fixed order; the first decisive rule wins.
3. Only `ALLOW` returns `EXECUTE`. `ESCALATE` returns `PAUSE` and creates a signed
   approval. `DENY` returns `BLOCK`.

| Verdict | Flow verb | Meaning |
|---|---|---|
| `ALLOW` | `EXECUTE` | Inside the auto envelope; the flow may call the refund API |
| `ESCALATE` | `PAUSE` | Outside the envelope; a human must approve before money moves |
| `DENY` | `BLOCK` | Violates a hard limit; do not retry, do not queue |

See `docs/POLICY_SPEC.md` for the full rule order and the risk math.

## The evidence property

Every decision and every override is written to a hash chain:

```
record[n].prev_hash == record[n-1].hash
```

Remove a record, reorder two, or edit a past payload and `verify()` fails at that
point. Deleting the *last* records leaves a consistent prefix, so when a secret is
configured the log also keeps an HMAC-signed head (`var/audit.jsonl.head`) and refuses
to append if the file no longer matches it. That turns "a logfile" into evidence an
auditor can accept, and it is the reason this should not be open-sourced until the
format is a moat. See `docs/SECURITY.md` for the limits (same-disk anchor).

## Layout

```
refundguard/           package
  policy.py            expected-loss engine
  audit.py             hash-chained log + signed head
  store.py             approval lifecycle (reference store)
  tokens.py            HMAC approval tokens + Slack signature verify
  slack.py             Block Kit card + action parsing
  intercept.py         the Connect-flow entry point
  server.py            local demo HTTP server
  dashboard.html       approval queue + decision ledger
policies/              policy packs (the content moat seed)
demo/                  canned scenarios
tests/                 68 tests, stdlib unittest
docs/                  policy spec, validation kit, deployment port, security, launch,
                       decision records (docs/decisions/)
```

## Security notes (read before showing a customer)

- Approval tokens are HMAC-signed, bound to a single approval, expiring at the policy
  SLA, and single-use. They are never written to the audit log; exporting the audit
  does not grant the ability to approve a refund. The secret comes from
  `REFUNDGUARD_SECRET`; the default is demo-only.
- `/slack/actions` verifies `X-Slack-Signature` and is **disabled (`503`)** unless
  `REFUNDGUARD_SLACK_SIGNING_SECRET` or `--slack-signing-secret` is set.
- The demo resolve endpoint records the approver as `local-demo`, not a name supplied
  by the caller. Production identity comes from the verified Slack interaction.
- Security headers (CSP with a per-response nonce, frame denial, nosniff,
  no-referrer) and a 1 MiB request-body cap are on by default. Internal errors are
  logged, not returned.
- **The demo dashboard returns the approval token to the browser.** That is a demo
  affordance. In production the only path to a token is the signed Slack interaction.
- The reference store is in-process. Multi-worker deployment requires the DynamoDB
  adapter described in `docs/DEPLOY.md`.
- Full threat model and accepted risks: `docs/SECURITY.md`.

## Status

Parked as a venture until validated. The next 90 days are **10 conversations, not 10
commits** â€” see `docs/VALIDATION.md`. If two of ten can name a dated, funded,
blocked autonomy project, unpark. If not, keep it parked and keep the receipt.
Launch stages (shadow mode first) are in `docs/LAUNCH.md`. The reasoning behind each
architectural choice, including the alternatives that were rejected, is in
`docs/decisions/`.

