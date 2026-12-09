"""Expected-loss policy engine.

The deliberate design choice here: this does NOT gate on amount alone.

An amount threshold ("auto-approve under $50") is the naive policy. It is easy to
demo and easy to copy. A payments/risk team will tell you the real primitive is
risk-adjusted expected loss:

    expected_loss = amount × risk_multiplier(customer, request)

where the multiplier is driven by repeat-refund behaviour, open disputes,
customer tenure, and (optionally) sentiment. Gate on that, and the policy is
both safer and much harder for a competitor to reduce to a number field.

See docs/POLICY_SPEC.md for the full rule order.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Callable

ALLOW = "ALLOW"
ESCALATE = "ESCALATE"
DENY = "DENY"

REQUIRED_SECTIONS = (
    "id",
    "version",
    "vertical",
    "hard_limits",
    "expected_loss",
    "escalation",
)


class PolicyError(ValueError):
    """Raised when a policy pack is malformed or a request is unusable."""


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass
class Decision:
    decision_id: str
    decision: str
    expected_loss_cents: int
    amount_cents: int
    currency: str
    risk_multiplier: float
    risk_factors: list[str]
    reasons: list[str]
    policy_id: str
    policy_version: str
    required_role: str | None
    request: dict[str, Any]
    customer: dict[str, Any]
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "Decision":
        fields = set(Decision.__dataclass_fields__)
        return Decision(**{k: v for k, v in data.items() if k in fields})


def load_policy(source: str | dict[str, Any]) -> dict[str, Any]:
    """Load a policy pack from a path or a dict and validate its shape."""
    if isinstance(source, str):
        with open(source, "r", encoding="utf-8") as fh:
            policy = json.load(fh)
    else:
        policy = dict(source)

    missing = [key for key in REQUIRED_SECTIONS if key not in policy]
    if missing:
        raise PolicyError(f"policy pack missing required sections: {', '.join(missing)}")
    return policy


def _as_float(value: Any, name: str) -> float:
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise PolicyError(f"{name} must be numeric, got {value!r}") from exc


def _as_int(value: Any, name: str) -> int:
    return int(round(_as_float(value, name)))


def _risk_multiplier(
    policy: dict[str, Any], customer: dict[str, Any]
) -> tuple[float, list[str]]:
    """Return (multiplier, human-readable factors)."""
    weights = policy.get("risk_weights", {})
    hl = policy["hard_limits"]

    multiplier = 1.0
    factors: list[str] = []

    refunds = _as_int(customer.get("refunds_90d", 0), "customer.refunds_90d")
    if refunds > 0:
        per = _as_float(weights.get("repeat_refund_penalty_per", 0.6), "repeat_refund_penalty_per")
        applied = 1.0 + per * refunds
        multiplier *= applied
        factors.append(f"repeat_refunds_90d={refunds} (x{applied:.2f})")

    disputes = _as_int(customer.get("open_disputes", 0), "customer.open_disputes")
    if disputes > 0:
        applied = _as_float(weights.get("open_dispute_multiplier", 2.5), "open_dispute_multiplier")
        multiplier *= applied
        factors.append(f"open_disputes={disputes} (x{applied:.2f})")

    tenure = _as_int(customer.get("tenure_days", 0), "customer.tenure_days")
    new_customer_days = _as_int(weights.get("new_customer_days", 90), "new_customer_days")
    if tenure < new_customer_days:
        applied = _as_float(weights.get("new_customer_multiplier", 1.5), "new_customer_multiplier")
        multiplier *= applied
        factors.append(f"tenure_days={tenure} < {new_customer_days} (x{applied:.2f})")

    if str(customer.get("sentiment", "")).lower() == "negative":
        applied = _as_float(
            weights.get("negative_sentiment_multiplier", 1.25),
            "negative_sentiment_multiplier",
        )
        multiplier *= applied
        factors.append(f"sentiment=negative (x{applied:.2f})")

    # Guard against a single pathological customer profile exploding the number.
    ceiling = _as_float(weights.get("max_multiplier", 25.0), "max_multiplier")
    if multiplier > ceiling:
        factors.append(f"multiplier capped at x{ceiling:.2f}")
        multiplier = ceiling

    _ = hl  # reserved for future per-tier caps
    return multiplier, factors


def evaluate(
    policy: dict[str, Any],
    request: dict[str, Any],
    customer: dict[str, Any],
    clock: Callable[[], str] = _utcnow,
) -> Decision:
    """Evaluate one refund request against a policy pack."""
    hl = policy["hard_limits"]
    el = policy["expected_loss"]
    currency = str(request.get("currency", hl["currency"])).upper()
    amount = _as_int(request.get("amount_cents"), "request.amount_cents")
    if amount <= 0:
        raise PolicyError("request.amount_cents must be positive")

    multiplier, factors = _risk_multiplier(policy, customer)
    expected_loss = int(round(amount * multiplier))

    reasons: list[str] = []
    decision: str

    refunds = _as_int(customer.get("refunds_90d", 0), "customer.refunds_90d")
    tenure = _as_int(customer.get("tenure_days", 0), "customer.tenure_days")
    request_reason = str(request.get("reason", "")).lower()

    # --- Rule order matters; first decisive rule wins. ---------------------
    if currency != str(hl["currency"]).upper():
        decision = DENY
        reasons.append(
            f"currency_mismatch: request={currency} policy={hl['currency']}"
        )
    elif amount > _as_int(hl["max_single_amount_cents"], "max_single_amount_cents"):
        decision = DENY
        reasons.append(
            "above_single_amount_ceiling: "
            f"{amount} > {hl['max_single_amount_cents']} cents"
        )
    elif request_reason in {r.lower() for r in hl.get("blocked_reasons", [])}:
        decision = DENY
        reasons.append(f"blocked_reason: {request_reason}")
    elif refunds > _as_int(
        hl.get("max_refunds_per_90d_hard", 10_000), "max_refunds_per_90d_hard"
    ):
        decision = DENY
        reasons.append(f"abuse_ceiling: refunds_90d={refunds}")
    elif expected_loss > _as_int(el["deny_above_cents"], "deny_above_cents"):
        decision = DENY
        reasons.append(
            f"expected_loss_above_deny_threshold: "
            f"{expected_loss} > {el['deny_above_cents']} cents"
        )
    else:
        auto_ok = (
            amount <= _as_int(hl["max_auto_amount_cents"], "max_auto_amount_cents")
            and tenure >= _as_int(hl["min_tenure_days_auto"], "min_tenure_days_auto")
            and refunds
            <= _as_int(hl["max_refunds_per_90d_auto"], "max_refunds_per_90d_auto")
            and expected_loss
            <= _as_int(el["auto_approve_below_cents"], "auto_approve_below_cents")
        )
        if auto_ok:
            decision = ALLOW
            reasons.append("within_auto_envelope")
        else:
            decision = ESCALATE
            if amount > _as_int(hl["max_auto_amount_cents"], "max_auto_amount_cents"):
                reasons.append(
                    f"amount_above_auto_cap: {amount} > {hl['max_auto_amount_cents']}"
                )
            if tenure < _as_int(hl["min_tenure_days_auto"], "min_tenure_days_auto"):
                reasons.append(
                    f"tenure_below_auto_min: {tenure} < {hl['min_tenure_days_auto']}"
                )
            if refunds > _as_int(hl["max_refunds_per_90d_auto"], "max_refunds_per_90d_auto"):
                reasons.append(
                    f"refund_frequency_above_auto_max: {refunds}"
                )
            if expected_loss > _as_int(el["auto_approve_below_cents"], "auto_approve_below_cents"):
                reasons.append(
                    f"expected_loss_above_auto_threshold: "
                    f"{expected_loss} > {el['auto_approve_below_cents']}"
                )
            if not reasons:
                reasons.append("outside_auto_envelope")

    required_role = (
        policy["escalation"].get("approver_role") if decision == ESCALATE else None
    )

    return Decision(
        decision_id=uuid.uuid4().hex,
        decision=decision,
        expected_loss_cents=expected_loss,
        amount_cents=amount,
        currency=currency,
        risk_multiplier=round(multiplier, 4),
        risk_factors=factors,
        reasons=reasons,
        policy_id=policy["id"],
        policy_version=policy["version"],
        required_role=required_role,
        request=dict(request),
        customer=dict(customer),
        created_at=clock(),
    )


def money(cents: int) -> str:
    """Format integer cents as a display string (demo/CLI convenience)."""
    sign = "-" if cents < 0 else ""
    cents = abs(int(cents))
    return f"{sign}${cents / 100:,.2f}"
