# Target list and scorecard

The 10-call test from `docs/VALIDATION.md`. Fill this before writing more code; the
result of this sheet decides whether the repo matters.

- Owner: __________
- Started: __________
- Calls complete: 0 / 10

## What counts

All five filters must be true. "Probably" is not a yes.

| Filter | Test |
|---|---|
| B2C e-commerce, ~50-500 support agents | Big enough to have a refund queue, small enough to reach a VP |
| Already live on Amazon Connect | Not migrating next year, not "evaluating" |
| AI agent live or actively buying | For customer interactions, with a budget line |
| Refund volume high enough that a human queue exists | There is a person whose job is approving refunds |
| A nameable person in finance or risk | Not just CX ops. A warm intro, mutual contact, or outbound name is fine |

## Scorecard

Blocker sentence is verbatim: *"project X is funded, blocked on approval, due on date
Y."* "Someday" or "on the roadmap" is `none`.

| # | Company | Connect live | AI agent live/buying | Refund queue | Finance/risk person + path | Blocker sentence (verbatim) | Would pay | Notes |
|---|---|---|---|---|---|---|---|---|
| 1 | | | | | | | | |
| 2 | | | | | | | | |
| 3 | | | | | | | | |
| 4 | | | | | | | | |
| 5 | | | | | | | | |
| 6 | | | | | | | | |
| 7 | | | | | | | | |
| 8 | | | | | | | | |
| 9 | | | | | | | | |
| 10 | | | | | | | | |

## Disqualified (keep the row, record why)

| Company | Failed filter | What they said |
|---|---|---|
| | | |

## Decision rule (pre-committed, do not edit after the first call)

| Result | Action |
|---|---|
| >= 2 of 10 name a dated, funded, blocked project | **Unpark.** Build shadow mode, land one pilot, charge for it. |
| 1 of 10 | Do not build. Ask that company to be a design partner for a discount, keep selling. |
| 0 of 10 | **Stay parked.** Then run the same five questions past 5 agent vendors (Sierra, Decagon, Intercom Fin, Ada, Amazon Q in Connect partners). If they have the same blocked-deal story, the business is the vendor SDK. |

## First finding

> If 10 qualifying companies cannot be assembled, write it here and date it. That is
> the result of the test, not a reason to widen the build.

______________________________________________________________

## Call discipline

- 15 minutes, no deck, no demo until question 4.
- Show the audit chain, not the Slack card (see `docs/DEMO_SCRIPT.md`).
- Capture the blocker sentence verbatim; never paraphrase it into something better.
- Do not offer a price first.
- Count dates and purchase orders, not enthusiasm.
