# The 10-call validation kit

This is the document that decides whether the repo matters. Read it before you write
another line of code.

The roast's kill shot was not technical. It was: **"AI is coming" is not a budget.**
A controller pays when a loss already happened, or when a funded project has a date
and the approver is the only thing in the way. So the only question worth asking is
whether those companies exist and can be found.

## Target list (build this before you build anything else)

Filters — all must be true:

- B2C e-commerce, roughly 50–500 support agents (big enough to matter, small enough
  to reach a VP).
- Already live on **Amazon Connect** (not migrating next year).
- Already running, or actively buying, an AI agent for customer interactions.
- Refund / credit volume high enough that a human queue exists.
- You can name a person in **finance or risk** — not just CX ops.

If you cannot assemble 10 companies meeting all five, the idea is not testable yet and
that is your first finding. Write it down.

## The calls

15 minutes. No deck. No demo until question 4. You are not pitching; you are
collecting one specific sentence: *"project X is funded, blocked on approval, due on
date Y."*

### 1. The incident probe
> "Walk me through the last refund that made someone uncomfortable — not the biggest,
> the one that caused a conversation afterwards."

Listen for: who noticed, how long it took, what changed. If there has never been one,
that is data too: this buyer has no scar tissue and no urgency.

### 2. The blocker probe
> "What customer-facing money actions is finance or legal currently blocking, and what
> date is that project supposed to ship?"

**This is the whole interview.** A named date is the signal. "Someday" is not.

### 3. The cost probe
> "If that project slipped a quarter, what would it cost — revenue, headcount, or just
> someone's bonus?"

If nobody can attach a number, the project is not real yet.

### 4. The approver probe (now you may show the dashboard)
> "Who signs off, and what would they need to see to say yes?"

Show the audit chain, not the Slack card. The card is what ops likes; the chain is
what the approver needs. Watch which one they lean toward — it tells you your buyer.

### 5. The payment probe
> "If this existed today, what would you expect to pay for it — and who would have to
> approve that line item?"

Do not offer a price first. Their number tells you whether this is a budget or a nice
to have.

## Disqualifiers (mark and move on)

| What they say | What it means |
|---|---|
| "We'd just build it" | Real, but that is the **vendor SDK** path (#3), not the ops sale. Note it and ask who else they'd tell. |
| "No plans for AI refunds" | Not now. Not a no forever. |
| "Send me a deck" | Polite no. Do not send a deck; ask for the blocker question instead. |
| "Our platform team owns Connect" | Wrong entry point. You need the person who owns the *policy*, not the instance. |

## Scorecard

| # | Company | Connect live | AI agent live/buying | Named finance person | Dated funded blocked project | Would pay | Notes |
|---|---|---|---|---|---|---|---|
| 1 | | | | | | | |
| … | | | | | | | |

## Decision rule (pre-committed)

- **≥ 2 of 10** name a dated, funded, blocked project → **unpark**. Build shadow mode,
  land one pilot, charge for it.
- **1 of 10** → do not build. Ask that one company to be a design partner in exchange
  for a discount, and keep selling.
- **0 of 10** → **stay parked.** Then run the same five questions past 5 agent vendors
  (Sierra, Decagon, Intercom Fin, Ada, Amazon Q in Connect partners). If *they* have the
  same blocked-deal story, the business is the vendor SDK (#3) and the buyer moved.

## Anti-patterns

- Demoing before question 4. The demo makes people polite and polite is noise.
- Asking "would you use this?" Everyone says yes. Ask what is blocked and when.
- Counting enthusiasm. Count dates and purchase orders.
- Building shadow mode, a UI, or a DynamoDB adapter before two dates exist.
