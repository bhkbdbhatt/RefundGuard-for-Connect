# Policy specification

A policy pack is a versioned JSON document. It is the seed of the only durable asset
in this product: a curated corpus of refund policies that survive an audit.

## Why expected loss, not amount

An amount threshold — *"auto-approve under $50"* — is the naive policy. It is easy to
demo, easy to copy, and wrong in both directions: it over-pays a new customer with
three refunds in 90 days, and it under-serves a ten-year customer asking for $60.

The engine computes:

```
expected_loss = amount_cents × risk_multiplier(customer, request)
```

`risk_multiplier` is the product of the applicable weights, capped by
`risk_weights.max_multiplier`.

| Factor | Default weight | Applies when |
|---|---|---|
| Repeat refunds | `1 + 0.6 × refunds_90d` | `refunds_90d > 0` |
| Open dispute | `× 2.5` | `open_disputes > 0` |
| New customer | `× 1.5` | `tenure_days < new_customer_days` |
| Negative sentiment | `× 1.25` | `sentiment == "negative"` |

Worked example — `$180`, 1 refund, 1 open dispute, 1200-day tenure, negative sentiment:

```
1.6 × 2.5 × 1.25 = 5.0    →    expected_loss = $900
```

The $180 refund is not a $180 decision. That sentence is the sales pitch.

## Rule order (first decisive rule wins)

| # | Condition | Verdict |
|---|---|---|
| 1 | `currency != hard_limits.currency` | `DENY` |
| 2 | `amount > max_single_amount_cents` | `DENY` |
| 3 | `reason ∈ blocked_reasons` | `DENY` |
| 4 | `refunds_90d > max_refunds_per_90d_hard` | `DENY` |
| 5 | `expected_loss > deny_above_cents` | `DENY` |
| 6 | all auto conditions hold | `ALLOW` |
| 7 | otherwise | `ESCALATE` |

Auto conditions (all must hold):

- `amount <= max_auto_amount_cents`
- `tenure_days >= min_tenure_days_auto`
- `refunds_90d <= max_refunds_per_90d_auto`
- `expected_loss <= auto_approve_below_cents`

## Fields

```json
{
  "id": "ecommerce-refund",
  "version": "1.0.0",
  "vertical": "ecommerce",
  "currency": "USD",
  "hard_limits": {
    "currency": "USD",
    "max_single_amount_cents": 500000,
    "max_auto_amount_cents": 25000,
    "min_tenure_days_auto": 30,
    "max_refunds_per_90d_auto": 2,
    "max_refunds_per_90d_hard": 10,
    "blocked_reasons": ["buyer_remorse", "price_matching"]
  },
  "risk_weights": {
    "repeat_refund_penalty_per": 0.6,
    "open_dispute_multiplier": 2.5,
    "new_customer_days": 90,
    "new_customer_multiplier": 1.5,
    "negative_sentiment_multiplier": 1.25,
    "max_multiplier": 25.0
  },
  "expected_loss": {
    "auto_approve_below_cents": 12000,
    "deny_above_cents": 300000
  },
  "escalation": {
    "channel": "slack",
    "approver_role": "supervisor",
    "sla_minutes": 15
  }
}
```

All money is integer cents. `version` is bumped on any semantic change, and the
version is written into every audit record — so a later dispute can be evaluated
against the policy that was actually in force.

## Known extensions (not built, on purpose)

- Per-tier overrides (`gold` vs `new`) instead of one global envelope.
- Time-of-day / staffing-aware escalation (during a queue surge, more auto; overnight,
  less).
- Reason allowlists per product category.
- A "shadow mode" that records would-be decisions without enforcing them — this is the
  cheapest thing to add next, because it lets a prospect pilot without changing any
  money flow.

Shadow mode is the recommended next feature *after* validation, not before.
