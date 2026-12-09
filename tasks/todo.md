# Task list

Plan: `tasks/plan.md`. Source specs: `docs/VALIDATION.md`, `docs/LAUNCH.md`.

Status key: `[ ]` not started, `[x]` done, `BLOCKED` entry condition not met.

---

## Phase 0: Pre-call instrument (ready now)

### Task 0.1: Target-list and scorecard worksheet

**Description:** Create the worksheet the 10-call test needs, so "can we even find 10
qualifying companies?" is answered on paper before any call. One row per company, the
five filters from `docs/VALIDATION.md`, plus the blocker sentence and a would-pay
column.

**Acceptance criteria:**
- [ ] 10 company rows, each with: Connect live (yes/no/unknown), AI agent live or
      buying, refund volume justifies a queue, named finance/risk person or contact
      path, blocker sentence, would-pay answer
- [ ] Rows that fail a filter are marked disqualified with the reason, not deleted
- [ ] The decision-rule table (>=2 unpark / 1 partner / 0 parked) is reproduced at the
      bottom and left unedited
- [ ] No company is listed without either a named person or an explicit "no contact
      yet" marker

**Verification:**
- [ ] Read it back: every row can be answered "yes/no/unknown" without a meeting
- [ ] Count qualifying rows; if < 10, the gap is written as the first finding

**Dependencies:** None
**Files:** `tasks/targets.md`
**Scope:** S (1 file, human research)

### Task 0.2: Repeatable demo and evidence script

**Description:** Write the 60-90 second walkthrough used on calls, and the exact
commands behind it. It must sell the evidence property, not the UI: show the chain
verifying, then break it, then show the signed head catching a truncation the chain
alone misses. End with the question the call is actually testing.

**Acceptance criteria:**
- [ ] Every step is a real command with expected output pasted beside it
- [ ] Includes the tamper demo: edit a record -> `verify` fails at that seq; delete the
      last line -> signed head reports a mismatch; restore the file afterwards
- [ ] Explains why the audit export is not an approval credential (ADR-003)
- [ ] Ends with "what is blocked, and what date is it due?", not a feature summary
- [ ] Includes a "pre-call verification" section (see Task 0.3)

**Verification:**
- [ ] Run every command in order on the current tree; output matches
- [ ] Time the walkthrough at under 2 minutes
- [ ] `python -m refundguard verify` is green again after the tamper/restore steps

**Dependencies:** None
**Files:** `docs/DEMO_SCRIPT.md`
**Scope:** S (1 file)

### Task 0.3: Dry-run the pre-call checklist on a clean checkout

**Description:** Prove the instrument works from a cold start, because the first call
is not the place to discover a stale audit log or a missing `.head`. This is a
verification task, not a code task.

**Acceptance criteria:**
- [ ] Fresh clone (or deleted `var/`) -> `python -m refundguard demo` -> `verify` green
- [ ] `python -m unittest discover -s tests -t .` is 68+ tests, OK
- [ ] `python -m refundguard serve` then `/health` returns `ok: true`; one manual
      `EXECUTE`, one `PAUSE` resolved, one `BLOCK` through the dashboard
- [ ] One tamper test performed and restored; `.head` exists after an anchored append
- [ ] Any doc claim that fails is filed as a task, not hand-waved

**Verification:**
- [ ] Paste the `Ran ... / OK` line and the `verify` line into the session evidence
- [ ] `git status` clean apart from gitignored `var/`

**Dependencies:** Task 0.2 (the commands come from the script)
**Files:** runtime only (`var/`, gitignored)
**Scope:** XS

### Checkpoint: Pre-call
- [ ] Tests green, demo green, verify green on a cold start
- [ ] `tasks/targets.md` has 10 rows with all five filters answered
- [ ] Demo script timed and rehearsed

---

## Phase 1: The 10 calls (human-owned)

### Task 1.1: Assemble the target list

**Description:** Fill Task 0.1's worksheet with real companies and real contact paths.
This is research plus network, not code.

**Acceptance criteria:**
- [ ] 10 rows pass all five filters, or the shortfall is documented per `docs/VALIDATION.md`
- [ ] Each qualifying row has a person in finance/risk and a way to reach them
- [ ] Disqualified companies stay in the sheet with the reason

**Verification:**
- [ ] Re-read the filters against each row; no "probably" in the finance-person column

**Dependencies:** Task 0.1
**Files:** `tasks/targets.md`
**Scope:** S

### Task 1.2: Run the five-question calls

**Description:** 15 minutes each, no deck, no demo before question 4. Capture the one
sentence that matters: "project X is funded, blocked on approval, due on date Y."

**Acceptance criteria:**
- [ ] 10 calls completed and scored (or fewer, with the reason for each gap)
- [ ] Each entry records the blocker sentence verbatim, or "none"
- [ ] Demo shown only after question 4, and only the audit chain first
- [ ] Would-pay answer captured without naming a price first

**Verification:**
- [ ] Count entries with a named date and a named owner; that is the only count that matters

**Dependencies:** Task 1.1
**Files:** `tasks/targets.md`
**Scope:** S per call, human-owned

### Task 1.3: Apply the decision rule

**Description:** Apply the pre-committed rule in `docs/VALIDATION.md` and write the
outcome down, including the "stay parked" branch.

**Acceptance criteria:**
- [ ] Outcome is one of: unpark (>=2), design partner (1), parked (0)
- [ ] If parked, 5 vendor calls (Sierra, Decagon, Intercom Fin, Ada, Amazon Q
      partners) are scheduled against the same five questions
- [ ] The reasoning is dated and appended to `ideas/refundguard-connect/roast.md`

**Verification:**
- [ ] The written outcome names the specific sentences that justify it

**Dependencies:** Task 1.2
**Files:** `ideas/refundguard-connect/roast.md`
**Scope:** XS

### Checkpoint: Unpark decision (hard gate)
- [ ] 10 entries, each with a blocker sentence or "none"
- [ ] Decision recorded before any Phase 2 task starts
- [ ] If the decision is "parked", Phases 2-4 stay `BLOCKED`

---

## Phase 2: Shadow mode (BLOCKED until >=2 dated, funded, blocked projects)

### Task 2.1: Shadow comparison harness

**Description:** Join audit decisions to an external refund-outcome export on
`contact_id:request_id` and report where the gate disagreed with the human. The gate
never grades itself, and the audit schema does not change. Design is observation-only:
no verb is honored.

**Acceptance criteria:**
- [ ] `python -m refundguard compare --audit <jsonl> --outcomes <csv> [--since <iso>]`
      prints per-verdict counts, a disagreement table, and an "unexpected ALLOW" list
- [ ] Refunds with no matching audit record, and audit records with no outcome, are
      counted separately (never silently dropped)
- [ ] Exit code is non-zero when an unexpected `ALLOW` exists, so it can run in CI
- [ ] Read-only: never appends to the audit log

**Verification:**
- [ ] `python -m unittest tests.test_compare`
- [ ] Fixture run reproduces a known ALLOW-vs-human-BLOCK disagreement
- [ ] `git diff --stat` shows no change to `refundguard/audit.py`

**Dependencies:** Task 1.3, Open Question 2 (outcome feed format)
**Files:** `refundguard/compare.py`, `refundguard/cli.py`,
`tests/test_compare.py`, `tests/fixtures/outcomes.csv`
**Scope:** M (4 files)

### Task 2.2: Tune the policy pack from disagreements

**Description:** Adjust the tenant policy pack where shadow data shows the gate was
wrong, and write down every change with the cases that motivated it. No code changes.

**Acceptance criteria:**
- [ ] Each change cites the disagreeing `request_id`s it addresses
- [ ] No hard limit is loosened without the design partner's written sign-off
- [ ] A fresh shadow run after the change reports a lower or fully explained rate
- [ ] Change log appended, never rewritten

**Verification:**
- [ ] Re-run Task 2.1 on the new pack; compare the two report outputs
- [ ] `python -m refundguard verify` still green

**Dependencies:** Task 2.1
**Files:** `policies/<tenant>.v1.1.json`, `docs/POLICY_CHANGELOG.md`
**Scope:** S

### Checkpoint: Shadow exit
- [ ] Two weeks of data on one tenant
- [ ] Zero unexpected `ALLOW` on a would-block case
- [ ] Disagreement rate explained case by case
- [ ] Partner accepts the tuned pack

---

## Phase 3: Pilot hardening (BLOCKED until shadow exit)

### Task 3.1: Kill switch and daily exposure ceiling

**Description:** `GATE_MODE=shadow|enforce` per tenant. In shadow the flow receives
`OBSERVE` (never `EXECUTE`); in enforce the verb is honored and a daily auto-approved
dollar ceiling is enforced outside the policy pack.

**Acceptance criteria:**
- [ ] Shadow mode can never return `EXECUTE` (test proves it)
- [ ] Enforce mode blocks once the tenant's daily auto-approved ceiling is reached
- [ ] The mode is recorded in the audit payload for every decision
- [ ] Default is `shadow` when the flag is absent

**Verification:**
- [ ] `python -m unittest tests.test_intercept tests.test_config`
- [ ] Manual: flip the flag, confirm the flow verb changes and the audit records it

**Dependencies:** Shadow exit
**Files:** `refundguard/config.py` (new), `refundguard/intercept.py`,
`refundguard/cli.py`, `tests/test_config.py`, `tests/test_intercept.py`
**Scope:** M

### Task 3.2: Verified approver identity and role enforcement

**Description:** Take the approver from the verified Slack interaction (or IdP), check
the role server-side, and refuse approvals from identities that lack
`required_role`. No client-supplied identity anywhere.

**Acceptance criteria:**
- [ ] Resolve requires a verified identity; body `actor` remains ignored
- [ ] `required_role` mismatch returns `403` and writes nothing
- [ ] Audit records the IdP subject, not a display name
- [ ] Tests cover: valid role, wrong role, missing identity, forged payload

**Verification:**
- [ ] `python -m unittest tests.test_approvals tests.test_server`
- [ ] Manual signed Slack payload resolves; unsigned/wrong-role do not

**Dependencies:** Task 3.1
**Files:** `refundguard/slack.py`, `refundguard/store.py`, `refundguard/server.py`,
`tests/test_approvals.py`, `tests/test_server.py`
**Scope:** M

### Task 3.3: Edge authentication, TLS, rate limiting

**Description:** Put an authenticating edge in front of the gate: SSO, TLS/HSTS,
per-identity rate limits, and a shared-store limiter. This is deployment
configuration plus a runbook, not application code.

**Acceptance criteria:**
- [ ] Unauthenticated requests are rejected at the edge; the app never sees them
- [ ] TLS only; HSTS enabled; no plaintext listener
- [ ] Burst and sustained limit tests return `429` without dropping legitimate traffic
- [ ] Rollback is a documented edge config revert, tested in staging

**Verification:**
- [ ] `curl` matrix from outside: no token, expired token, valid token, over-limit
- [ ] `docs/EDGE.md` runbook followed by someone who did not write it

**Dependencies:** Task 3.2, an AWS/staging account
**Files:** `docs/EDGE.md`, infra config samples
**Scope:** M (human-assisted)

### Task 3.4: DynamoDB store adapter with conditional writes

**Description:** Implement the store interface against a DynamoDB single table,
preserving idempotency on `contact_id:request_id` for every verdict, seq-ordered
ledger reads, and conditional writes that fail on conflict.

**Acceptance criteria:**
- [ ] Idempotency covers `ALLOW`, `DENY`, and `ESCALATE` (the historical bug)
- [ ] Ledger read returns newest-first, seq-ordered pages without a scan
- [ ] Concurrent duplicate writes produce one record and one audit entry
- [ ] A new ADR records the dependency decision (boto3 or equivalent)

**Verification:**
- [ ] `python -m unittest tests.test_store_dynamo` against a local emulator
- [ ] Port the existing store contract tests; they must pass unchanged

**Dependencies:** Task 3.3, new ADR, Open Question 4
**Files:** `refundguard/store_dynamo.py` (new), `tests/test_store_dynamo.py`,
`pyproject.toml`, `docs/decisions/ADR-008-dynamodb-dependency.md`
**Scope:** M

### Task 3.5: Ship the signed head to WORM storage

**Description:** Move the anchor off the writer's disk: ship `<log>.head` to S3 Object
Lock (or a second account) on a bounded interval, and make verification compare
against the off-box copy. Same-disk anchors stop being the authority.

**Acceptance criteria:**
- [ ] Head ships on a bounded interval; a missed shipment alerts
- [ ] Deleting the local `.head` is detectable because the off-box copy disagrees
- [ ] Verify can run against the off-box copy offline
- [ ] Documented RPO: how many records can be lost before detection

**Verification:**
- [ ] Simulated local head deletion -> verification fails with an off-box mismatch
- [ ] Restore drill: verify from the WORM copy alone

**Dependencies:** Task 3.4
**Files:** `refundguard/anchor.py` (new), `tests/test_anchor.py`,
`docs/DEPLOY.md`
**Scope:** M

### Task 3.6: PII retention and a tested deletion path

**Description:** Decide what customer data the audit needs, minimize it at write time,
and implement a deletion path that does not break the chain. Truncating the log is
never the answer; the likely design is per-record encryption with crypto-shredding, or
segmented logs with a retention export.

**Acceptance criteria:**
- [ ] Retention period documented and approved by the partner (Open Question 5)
- [ ] Deletion removes PII while `verify` stays green for surviving records
- [ ] Deletion is itself audited (who deleted what, when), without re-adding the PII
- [ ] A restore-from-archive drill proves deleted data stays deleted

**Verification:**
- [ ] Deletion drill on a copy: PII gone, chain intact, deletion event present
- [ ] `python -m refundguard verify` green after deletion

**Dependencies:** Task 3.5, legal input
**Files:** `docs/RETENTION.md`, `refundguard/retention.py`, `tests/test_retention.py`
**Scope:** M

### Checkpoint: Before real money moves
- [ ] All `docs/LAUNCH.md` "must be true" items checked with evidence
- [ ] Rollback table demonstrated end to end
- [ ] On-call owner named; runbook reviewed

---

## Phase 4: Gated pilot (operations)

### Task 4.1: One tenant, enforce mode, shadow in parallel

**Description:** Flip one tenant to `GATE_MODE=enforce` with a low auto amount ceiling,
keep shadow running for comparison, and evaluate the rollout thresholds at each step.

**Acceptance criteria:**
- [ ] One tenant enforced; all others untouched
- [ ] Thresholds table evaluated and signed off at 5% / 25% / 50% / 100%
- [ ] Kill switch tested in production (flip to shadow and back)
- [ ] Chain verification and approval SLA monitored, with paging on `gate.error` and
      `audit.verify_failed`

**Verification:**
- [ ] First-hour checklist from `docs/LAUNCH.md` completed after the flip
- [ ] Threshold evidence attached to the rollout record

**Dependencies:** All Phase 3 tasks
**Files:** config only
**Scope:** M (operations)

### Checkpoint: Pilot complete
- [ ] 100% for two weeks, no unexpected `ALLOW`, budget intact
- [ ] `GATE_MODE` removal scheduled per `docs/LAUNCH.md`
