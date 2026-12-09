# Roast: RefundGuard for Connect

**One-liner:** For B2C contact-center operators on Amazon Connect, RefundGuard is a policy gate that decides whether an AI or human agent may issue a refund/credit/cancellation and escalates over-threshold requests to a human — instead of manual handling or a bespoke Lambda plus spreadsheet.

*Session date: 2026-12-09. Buyer assumed: VP CX (later shifted to finance/risk). Vertical: e-commerce. Business shape chosen: open-source core + paid support. 90-day bar: demo + one pilot.*

---

## Kill Shots

1. **"AI is coming" is not a purchasing trigger.** No incident and no dated executive mandate means no budget line. The claimed TAM — "every e-commerce, travel, telecom and SaaS contact center" — collapses to a small, findable list of companies that just got burned or are already funded to hit a deadline. None were named.
2. **The technology is a free afternoon.** A ~150-line Lambda plus Cedar (AWS's own open-source policy language) is the entire original product. There is no IP in the gate, and no amount of no-code UI hides that from the first platform engineer in the room.
3. **Open-source core + paid support has no first dollar.** The free tier is the product; support revenue presupposes a support org and a user base that do not exist. The monetization shape was chosen before the business was.
4. **The no-code UI is the most expensive component and the least defensible.** Amazon Connect Step-by-Step Guides already ship forms. Rebuilding a worse version of an included feature is the classic governance-startup death.

## What Survived

- **The diagnosis is correct and genuinely sharp:** the blocker to customer-ops autonomy is finance/legal, not model quality. Most of the market still does not see this.
- **The approval UX is good and cheap:** pause the action, one-click Approve/Reject where the supervisor already lives.
- **Finance/risk as the buyer is a better wedge than ops** — the founder found this mid-session, unprompted.
- **Refunds are the right wedge** into a larger authorization layer for agent actions. If anything here is a company in five years, that is the shape, built from here.

## Hand-Waved

- Who pays, how much, and why the free version does not cannibalize the paid one
- What AWS / Stripe / Zendesk do the moment this shows traction
- Where risk-adjusted signals (fraud score, repeat-refunder history) come from
- **A named design partner** — the one thing that decides whether any of the above matters
- Whether "sentiment" is a real-time signal or a demo prop

## Riskiest Assumption

**That a controller will pay to prevent a loss that has not happened yet.**

- **Cheapest test:** 10 calls with finance/risk leads at e-commerce brands already running AI in Amazon Connect. One question: *"What is blocked, and what is the date on it?"* If fewer than 2 can name a dated, funded, blocked project, the idea is dead as an ops product. Cost: about two weeks, zero code. See `docs/VALIDATION.md`.

## Verdict

**PARK.**

The problem is real and the read on the buyer is better than most. But the founder had a feature, not a business, and the two cheapest signals — a named partner and a payer — were the two designed around. Parking is a verdict on sequence, not on the idea: the correct next 90 days is 10 conversations and a notebook, not a Lambda.

**Unpark condition:** a named company with a dated, funded autonomy project they cannot ship. When that exists, the minimal audit build in this repository comes off the shelf in a weekend.

### Reshape if unparked

- Sell the **evidence trail**, not the gate (direction #1).
- Ship the **smallest** version: signed approval + immutable audit log (#5).
- Keep policy as a **versioned pack**, not a UI (#2).
- Reserve **vendor SDK** (#3) as the distribution play once one payer exists.
- Gate on **expected loss**, never on amount alone.
