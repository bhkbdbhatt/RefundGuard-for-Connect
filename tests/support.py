import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POLICY = json.loads((ROOT / "policies" / "ecommerce-refund.v1.json").read_text(encoding="utf-8"))


def customer(**over):
    base = {
        "customer_id": "c1",
        "tenure_days": 900,
        "refunds_90d": 0,
        "open_disputes": 0,
        "sentiment": "neutral",
        "tier": "gold",
    }
    base.update(over)
    return base


def refund(**over):
    base = {
        "request_id": "r1",
        "amount_cents": 3900,
        "currency": "USD",
        "reason": "damaged_item",
    }
    base.update(over)
    return base
