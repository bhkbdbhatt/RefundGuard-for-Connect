# Implementation Plan: Validate, then earn the pilot

Source specs: `docs/VALIDATION.md` (the gate), `docs/LAUNCH.md` (stages and red rows),
`docs/decisions/` (constraints), `ideas/refundguard-connect/roast.md` (verdict).

## Overview

The local instrument is built and hardened; the venture is parked. The remaining work
is not "more product". It is: prepare the artifacts the 10 calls need, run the calls,
apply the pre-committed decision rule, and only then build shadow mode. Everything
past shadow mode is conditional and sequenced by the red rows in `docs/LAUNCH.md`.

This plan is deliberately front-loaded with cheap work. Phase 0 is two documents and a
pre-call check. Phase 1 is human conversations. Code resumes only at Task 2.1, and
only if at least two of ten calls name a dated, funded, blocked project.

**Rule for this plan:** a conditional task that starts early is a plan violation, not
initiative. `docs/VALIDATION.md` lists "building shadow mode, a UI, or a DynamoDB
adapter before two dates exist" as an explicit anti-pattern.

## Architecture Decisions

- **The gate decides when code resumes.** Phases 2-4 carry an entry condition, not a
  date. If the condition fails, the plan ends at Phase 1 with a written finding.
- **Shadow mode is observation-only** (`docs/LAUNCH.md` Stage 2). The Connect flow
  calls the gate *after* the refund executes and ignores the returned verb. No money
  is gated, no approval queue is live, and a wrong verdict breaks nothing.
- **Ground truth comes from outside the gate.** Shadow comparison joins audit records
  to an exported refund-outcome feed on `contact_id:request_id`. The gate is never
  asked to grade itself, and the audit schema does not change for reporting.
- **Hardening order is dependency-ordered:** kill switch -> approver identity -> edge
  auth/TLS/rate limits -> DynamoDB store -> WORM anchor -> PII retention. Each layer
  assumes the previous one exists; reordering produces a security claim that is not
  true.
- **New dependencies are an ADR event.** `ADR-006` holds stdlib-only until Phase 3.
  Introducing boto3 (DynamoDB) or an IdP SDK requires a new ADR that records the
  dependency budget it breaks.
- **The audit format does not change for reporting.** Comparison output is derived;
  the evidence trail stays append-only and forward-compatible.

## Task List

Detailed task cards (acceptance criteria, verification, files) are in
`tasks/todo.md`. This section is the ordered index.

### Phase 0: Pre-call instrument (agent-executable now)
- [ ] Task 0.1: Target-list and scorecard worksheet (`tasks/targets.md`)
- [ ] Task 0.2: Repeatable demo/evidence script (`docs/DEMO_SCRIPT.md`)
- [ ] Task 0.3: Run the pre-call checklist against a fresh checkout

### Checkpoint: Pre-call
- [ ] `python -m unittest discover -s tests -t .` is green
- [ ] `python -m refundguard demo` produces the expected verbs, `verify` stays green
- [ ] Every command in `docs/DEMO_SCRIPT.md` has been run as written
- [ ] `tasks/targets.md` has 10 rows with all five filters filled or marked "no contact"

### Phase 1: The 10 calls (human-owned; see `docs/VALIDATION.md`)
- [ ] Task 1.1: Assemble 10 qualifying companies or record why 10 cannot be assembled
- [ ] Task 1.2: Run the five-question calls and fill the scorecard
- [ ] Task 1.3: Apply the pre-committed decision rule and write the outcome

### Checkpoint: Unpark decision (hard gate)
- [ ] Scorecard has 10 completed entries, each with the blocker sentence or "none"
- [ ] Decision recorded: >=2 unpark / 1 design partner / 0 stay parked
- [ ] If 0: the 5 vendor calls are scheduled before any Phase 2 work

### Phase 2: Shadow mode (ONLY if >=2 dated, funded, blocked projects)
- [ ] Task 2.1: Shadow comparison harness (`refundguard/compare.py` + CLI + tests)
- [ ] Task 2.2: Tune the policy pack from disagreements (no code change)

### Checkpoint: Shadow exit
- [ ] Two weeks of shadow data on one tenant
- [ ] Zero unexpected `ALLOW` on a request a supervisor would have blocked
- [ ] Disagreement rate explained case by case
- [ ] Policy diffs reviewed by the design partner

### Phase 3: Pilot hardening (ONLY after shadow exit)
- [ ] Task 3.1: `GATE_MODE` kill switch + daily auto-approved dollar ceiling
- [ ] Task 3.2: Verified approver identity and role enforcement
- [ ] Task 3.3: Edge authentication, TLS, and rate limiting
- [ ] Task 3.4: DynamoDB store adapter with conditional writes
- [ ] Task 3.5: Ship the signed head to WORM storage
- [ ] Task 3.6: PII retention and tested deletion path

### Checkpoint: Before real money moves
- [ ] Every `docs/LAUNCH.md` "What must be true" item is checked, with evidence
- [ ] Rollback table demonstrated, including the audit-tampering path
- [ ] On-call owner named and runbook reviewed

### Phase 4: Gated pilot (operations, not code)
- [ ] One tenant behind `GATE_MODE=enforce`, shadow running in parallel
- [ ] Rollout thresholds from `docs/LAUNCH.md` evaluated at each step

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Fewer than 10 qualifying companies can be found | High - first finding, blocks everything | Record it as the result; widen to the 5 agent vendors per `docs/VALIDATION.md` |
| Demo contradicts docs in front of a partner | High - destroys the evidence story | Task 0.3 runs the script on a clean checkout before the first call |
| Shadow mode cannot see the real refund outcome | High - no comparison, no exit gate | Decide the outcome export in Open Question 2 before Task 2.1 |
| Partner enthusiasm mistaken for a dated, funded project | High - the original kill shot | Count sentences with dates and owners; nothing else counts |
| DynamoDB/boto3 breaks the stdlib-only constraint quietly | Medium - supply chain and setup cost | New ADR required in Task 3.4; dependency budget stated there |
| WORM anchor lag leaves a truncation window | Medium - evidence gap | Anchor on a bounded interval, document the RPO, alert on missed anchors |
| Approver identity is verified by Slack but not authorized by finance | Medium - wrong signer | Task 3.2 enforces `required_role` from the verified identity, not the display field |
| Pilot scope creeps into the UI/platform | Medium - repeats the roast | ADR-007 is the written answer; any new surface needs a superseding ADR |

## Open Questions

1. **Target list:** do you have warm paths to finance/risk leads at 10 e-commerce
   companies already on Amazon Connect? Phase 1 cannot start without them.
2. **Ground truth for shadow mode:** which system can export executed refund outcomes
   keyed by `contact_id:request_id` (Connect contact trace, refund service, or a
   finance CSV)? This decides Task 2.1's input format.
3. **Design partner commitment:** after two dates exist, will that partner run the
   gate in shadow for two weeks? If not, Phase 2 has no exit gate.
4. **Dependency budget:** is boto3 acceptable in Phase 3, or must the DynamoDB adapter
   stay in a separately deployed component? This changes Task 3.4's shape.
5. **Retention:** what PII retention period will the partner's legal team accept?
   Task 3.6 cannot be specified without it.
6. **Plan approval:** this plan is written but not yet approved. Do not start Phase 0
   tasks beyond the worksheet until it is reviewed.
