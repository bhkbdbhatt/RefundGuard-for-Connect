"""The interception path: one function, called inside an Amazon Connect flow
immediately before the refund API executes.

It returns one of three verbs:
  EXECUTE  -> the flow may call the refund API
  PAUSE    -> the flow must not proceed; a human approval is pending
  BLOCK    -> the request violates a hard policy limit; do not retry
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from . import slack
from .audit import AuditLog
from .policy import ALLOW, DENY, ESCALATE, Decision, evaluate
from .store import MemoryStore, new_approval

VERBS = {ALLOW: "EXECUTE", ESCALATE: "PAUSE", DENY: "BLOCK"}


class Notifier(Protocol):
    def escalation(self, approval: Any, blocks: dict[str, Any]) -> None: ...


class LogNotifier:
    """Stand-in for the EventBridge -> Slack/Teams/Cases route."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def escalation(self, approval: Any, blocks: dict[str, Any]) -> None:
        self.sent.append({"approval_id": approval.approval_id, "blocks": blocks})


@dataclass
class Context:
    policy: dict[str, Any]
    store: MemoryStore
    secret: str
    notifier: Notifier
    audit: AuditLog


def _validate(event: dict[str, Any]) -> tuple[str, dict[str, Any], dict[str, Any]]:
    if not isinstance(event, dict):
        raise ValueError("event must be an object")
    contact_id = event.get("contact_id")
    if not contact_id:
        raise ValueError("event.contact_id is required")
    refund = event.get("refund")
    customer = event.get("customer")
    if not isinstance(refund, dict) or not isinstance(customer, dict):
        raise ValueError("event.refund and event.customer must be objects")
    if "request_id" not in refund:
        raise ValueError("event.refund.request_id is required")
    return str(contact_id), refund, customer


def _approval_ttl(policy: dict[str, Any]) -> int:
    """Approval lifetime is the escalation SLA, not an arbitrary day.

    A refund approval that outlives the SLA is a stale authorization; the token
    is only as safe as its window. Fall back to 24h for packs without an SLA.
    """
    try:
        minutes = int(policy.get("escalation", {}).get("sla_minutes", 1440))
    except (TypeError, ValueError):
        minutes = 1440
    return max(60, minutes * 60)


def process(event: dict[str, Any], ctx: Context) -> dict[str, Any]:
    contact_id, refund, customer = _validate(event)
    refund.setdefault("contact_id", contact_id)

    key = f"{contact_id}:{refund['request_id']}"
    prior = ctx.store.find_decision(key)
    if prior is not None:
        approval = ctx.store.find_approval_by_key(key)
        return _render(prior, approval, replay=True)

    decision = evaluate(ctx.policy, refund, customer)
    decision.request.setdefault("policy_id", decision.policy_id)
    decision.request.setdefault("policy_version", decision.policy_version)
    audit_record = ctx.store.record_decision(decision)

    approval = None
    if decision.decision == ESCALATE:
        approval = new_approval(
            decision, contact_id, ctx.secret, ttl=_approval_ttl(ctx.policy)
        )
        approval = ctx.store.create_approval(approval)
        ctx.notifier.escalation(approval, slack.approval_blocks(approval))

    result = _render(decision, approval)
    result["audit"] = {"seq": audit_record["seq"], "hash": audit_record["hash"]}
    return result


def _render(
    decision: Decision, approval: Any, replay: bool = False
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "request_id": decision.request.get("request_id"),
        "decision_id": decision.decision_id,
        "decision": decision.decision,
        "action": VERBS[decision.decision],
        "amount_cents": decision.amount_cents,
        "currency": decision.currency,
        "expected_loss_cents": decision.expected_loss_cents,
        "risk_multiplier": decision.risk_multiplier,
        "risk_factors": decision.risk_factors,
        "reasons": decision.reasons,
        "policy": {
            "id": decision.policy_id,
            "version": decision.policy_version,
        },
        "replay": replay,
    }
    if approval is not None:
        result["approval"] = {
            "approval_id": approval.approval_id,
            "status": approval.status,
            "required_role": approval.required_role,
            "expires_at": approval.expires_at,
        }
        result["escalation"] = slack.approval_blocks(approval)
    return result
