# Demo script: the evidence trail in 90 seconds

For the 10 validation calls in `docs/VALIDATION.md`. Show the **chain**, not the
dashboard. The dashboard is what ops likes; the chain is what the approver needs.

Rules:
- No demo before question 4. Demoing early makes people polite, and polite is noise.
- Show the chain verifying, then break it, then show a truncation the chain alone
  cannot see.
- End with the blocker question, not a feature summary.

Commands are PowerShell (Windows). Every output below was captured from this commit;
hashes and request ids change per run.

## Step 0 - clean run (10s)

Stop any rehearsal server on port 8799 first, then:

```powershell
Remove-Item -Recurse -Force var/dryrun -ErrorAction SilentlyContinue
python -m refundguard --audit var/dryrun/audit.jsonl demo
```

Expected (amounts fixed, request ids random):

```
scenario                         amount   exp.loss  verb     decision
------------------------------------------------------------------------------------
Loyal customer, damaged item     $39.00     $39.00  EXECUTE  ALLOW
New customer, full refund        $89.00    $133.50  PAUSE    ESCALATE
Repeat refunder, 3 in 90 day    $120.00    $336.00  PAUSE    ESCALATE
Open dispute + angry            $180.00    $900.00  PAUSE    ESCALATE
Abuse ceiling, 12 refunds        $60.00    $922.50  BLOCK    DENY
Above deny threshold          $4,000.00  $4,000.00  BLOCK    DENY
Blocked policy reason            $20.00     $20.00  BLOCK    DENY
------------------------------------------------------------------------------------
audit chain: ok: 10 records, chain intact
audit file : var/dryrun/audit.jsonl
```

Say: *"Seven scenarios, three verdicts. Ten records because each escalation writes its
approval request too. The last line is the log verifying its own writes."*

## Step 1 - verify on demand (5s)

```powershell
python -m refundguard --audit var/dryrun/audit.jsonl verify
```

```
ok: 10 records, chain intact
```

Note the flag order: `--audit` is global and goes **before** `verify`.

## Step 2 - edit one record; the chain catches it (15s)

Work on a copy so the clean log stays clean.

```powershell
New-Item -ItemType Directory -Force var/tamper | Out-Null
Copy-Item var/dryrun/audit.jsonl var/tamper/audit.jsonl
Copy-Item var/dryrun/audit.jsonl.head var/tamper/audit.jsonl.head
@'
from pathlib import Path
p = Path("var/tamper/audit.jsonl")
t = p.read_text(encoding="utf-8")
p.write_text(t.replace("ALLOW", "DENY", 1), encoding="utf-8")
'@ | python -
python -m refundguard --audit var/tamper/audit.jsonl verify
```

```
tampered record at seq 1: hash mismatch (stored f1cad9ef0cdf..., recomputed cc06f3c9ec64...)
```

Say: *"The hash commits to the payload. Change 'allow' to 'deny' and the stored hash no
longer matches. It fails at the exact sequence number."*

## Step 3 - delete the last record; the signed head catches it (15s)

The chain alone verifies a consistent prefix. This is why the head exists.

```powershell
New-Item -ItemType Directory -Force var/tamper-tail | Out-Null
Copy-Item var/dryrun/audit.jsonl var/tamper-tail/audit.jsonl
Copy-Item var/dryrun/audit.jsonl.head var/tamper-tail/audit.jsonl.head
@'
from pathlib import Path
p = Path("var/tamper-tail/audit.jsonl")
lines = p.read_text(encoding="utf-8").splitlines()
p.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
'@ | python -
python -m refundguard --audit var/tamper-tail/audit.jsonl verify
```

```
chain intact but audit log does not match its signed head (file seq 9, signed head seq 10)
```

Say: *"Nine records still chain perfectly. A hash chain cannot see a deleted tail. The
HMAC-signed head can, and the writer refuses to append after this."*

## Step 4 - the export is evidence, not a credential (10s)

```powershell
python -m refundguard --audit var/dryrun/audit.jsonl export | Select-String '"token"'
```

Expected: **no output**. Say: *"Approval tokens are never written to the log. If this
file leaks, you have the record, not the ability to approve a refund."* (ADR-003)

## Step 5 - the live surface, after question 4 (40s)

In one terminal:

```powershell
python -m refundguard --audit var/dryrun/audit.jsonl serve --port 8799
```

Open `http://127.0.0.1:8799`. The dashboard shows four metrics, the decision ledger,
the policy panel, and the pending queue. Click "Verify now" - it stays green.

API equivalents, for rehearsal:

```powershell
function Post-Json($uri, $obj) {
  Invoke-RestMethod -Method Post -Uri $uri -ContentType "application/json" -Body ($obj | ConvertTo-Json -Depth 6)
}

$allow = Post-Json "http://127.0.0.1:8799/api/simulate" @{
  contact_id = "cus-alice"
  customer = @{ tenure_days = 900; refunds_90d = 0; open_disputes = 0; sentiment = "neutral"; tier = "gold" }
  refund = @{ amount_cents = 3900; currency = "USD"; reason = "damaged_item" }
}
"$($allow.action) / $($allow.decision)"          # EXECUTE / ALLOW

$esc = Post-Json "http://127.0.0.1:8799/api/simulate" @{
  contact_id = "cus-bob"
  customer = @{ tenure_days = 12; refunds_90d = 0; open_disputes = 0; sentiment = "neutral"; tier = "new" }
  refund = @{ amount_cents = 8900; currency = "USD"; reason = "unwanted_gift" }
}
"$($esc.action) / $($esc.decision)"              # PAUSE / ESCALATE

$pending = Invoke-RestMethod "http://127.0.0.1:8799/api/pending"
$item = $pending.approvals | Where-Object { $_.approval_id -eq $esc.approval.approval_id }
$resolved = Post-Json "http://127.0.0.1:8799/api/approvals/$($item.approval_id)/resolve" @{
  decision = "APPROVED"; token = $item.token; actor = "mallory"
}
"$($resolved.approval.status) by $($resolved.approval.resolved_by)"   # APPROVED by local-demo

$deny = Post-Json "http://127.0.0.1:8799/api/simulate" @{
  contact_id = "cus-grace"
  customer = @{ tenure_days = 400; refunds_90d = 0; open_disputes = 0; sentiment = "neutral"; tier = "silver" }
  refund = @{ amount_cents = 2000; currency = "USD"; reason = "buyer_remorse" }
}
"$($deny.action) / $($deny.decision)"            # BLOCK / DENY
```

Point at `APPROVED by local-demo`: the body said `mallory`; the server assigned the
identity. Say: *"The record cannot be made to say a person approved this on a path with
no authentication."* (ADR-005)

Then:

```powershell
Invoke-RestMethod "http://127.0.0.1:8799/api/audit/verify" | ConvertTo-Json -Compress
```

```json
{"ok":true,"detail":"ok: 15 records, chain intact","records":15}
```

```powershell
try { Invoke-WebRequest -Method Post -Uri "http://127.0.0.1:8799/slack/actions" -ContentType "application/json" -Body "{}" | Out-Null; "200" }
catch { [int]$_.Exception.Response.StatusCode }
```

```
503
```

Say: *"The Slack approval route is off unless a signing secret is configured. An
unverified approval endpoint is worse than none."* (ADR-004)

Dashboard after the three API calls: 10 decisions in the ledger, 3 approvals still
pending, blocked total `$4,100.00`.

## Step 6 - close (10s)

Ask the question the whole call exists to test:

> "What customer-facing money actions is finance or legal blocking right now, and what
> date is that project supposed to ship?"

Then stop talking. A named date is the signal; "someday" is not.

Do not send a deck. Do not show the Slack card unless they ask - it is the ops surface,
not the approver's.

## Pre-call verification

Run this on the tree you will demo, not on a memory of it:

- [ ] Fresh `var/dryrun`: `demo` prints 10 records and `chain intact`
- [ ] `verify` prints `ok: 10 records, chain intact`
- [ ] Step 2 prints `tampered record at seq 1`
- [ ] Step 3 prints `does not match its signed head`
- [ ] Step 4 prints nothing for `"token"`
- [ ] Dashboard: 4 metrics, ledger rows, pending cards, "Verify now" green
- [ ] One `EXECUTE`, one resolved `PAUSE` (`local-demo`), one `BLOCK`
- [ ] `/slack/actions` returns `503` without a secret
- [ ] `python -m unittest discover -s tests -t .` prints `Ran 71 tests` and `OK`

If any step fails, do not demo. Fix it, then run this list again.
