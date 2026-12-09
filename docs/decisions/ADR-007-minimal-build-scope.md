# ADR-007: Build the minimal instrument, not the platform

## Status
Accepted

## Date
2026-12-09

## Context

The original pitch was a four-service platform: a no-code rules UI, an open-source
core, a gate for every agent action, and a deployed AWS stack. The roast's verdict was
**PARK as a venture** until at least two of ten validation calls name a dated, funded,
blocked autonomy project.

That verdict does not make the work worthless; it changes what the repository is for.
It is a **validation instrument**: something concrete enough to put in front of a
finance lead, small enough to build before the interviews, and honest about what it
does not do.

## Decision

Build only what is needed to demonstrate and test the core claim - *controlled
autonomy with an evidence trail* - and explicitly refuse the rest:

| Not built | Why |
|---|---|
| No-code rules UI | Amazon Connect Step-by-Step Guides already ship forms; a worse rebuild is the most expensive, least defensible part of the pitch |
| Open-source core | The audit format and policy corpus are the durable asset; giving them away suppresses the willingness-to-pay signal |
| A gate for every agent action | That is the v3 platform, not the wedge |
| A deployed AWS stack | Untested infrastructure is how demos die; deployment is a documented port in `docs/DEPLOY.md` |
| A "full automation" story | The value is controlled autonomy, not removing humans |

The purchase hypothesis is that finance buys the **evidence trail**, and the gate is
the feature the evidence trail requires. The minimal build therefore invests in the
audit chain ([ADR-001](ADR-001-hash-chained-audit.md)), its anchor
([ADR-002](ADR-002-signed-head-anchor.md)), and capability scoping
([ADR-003](ADR-003-approval-token-scope.md)) before it invests in surface area.

## Alternatives Considered

### Build the full four-service platform first
- Pros: a more impressive demo; covers more of the eventual product.
- Cons: months of work on unvalidated assumptions, most of it in the part the roast
  called least defensible.
- Rejected.

### Build nothing and only do customer interviews
- Pros: cheapest possible test.
- Cons: "would you pay for this?" is hypothetical; a working evidence trail produces
  a concrete reaction and surfaces requirements interviews miss.
- Rejected: the instrument is the artifact the conversations are about.

### Open-source the core to drive adoption
- Pros: distribution, contributions, credibility.
- Cons: gives away the only moat and weakens the signal that anyone would pay.
- Rejected until the format is proven valuable.

## Consequences

- Scope creep has a written answer: point at this ADR and the README's "not doing"
  table.
- The build stays small enough to audit end to end, which is a claim the product
  itself depends on.
- The gate only covers refund-shaped decisions; other agent actions are out of scope
  even though the audit format could describe them.
- Further code is gated on the 10-call test in `docs/VALIDATION.md`. If two of ten
  calls name a dated, funded, blocked project, unpark. If not, keep it parked and
  keep the receipt.
- Launch stages (shadow mode first) live in `docs/LAUNCH.md`; this ADR does not
  authorize a production pilot.
