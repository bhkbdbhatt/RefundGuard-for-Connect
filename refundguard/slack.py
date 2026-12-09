"""Slack Block Kit rendering and action parsing.

The card is intentionally boring: amount, expected loss, why it escalated, and two
buttons. Approval UX that requires a supervisor to open another tool is approval UX
that creates a queue.
"""

from __future__ import annotations

import re
import time
from typing import Any

from .policy import money
from .store import Approval

ACTION_APPROVE = "refundguard_approve"
ACTION_REJECT = "refundguard_reject"


def approval_blocks(approval: Approval) -> dict[str, Any]:
    reasons = " · ".join(approval.reasons) or "outside auto envelope"
    customer = approval.customer or {}
    fields = [
        {"type": "mrkdwn", "text": f"*Amount*\n{money(approval.amount_cents)} {approval.currency}"},
        {
            "type": "mrkdwn",
            "text": f"*Expected loss*\n{money(approval.expected_loss_cents)} {approval.currency}",
        },
        {
            "type": "mrkdwn",
            "text": f"*Customer*\n{approval.contact_id} · tenure {customer.get('tenure_days', '?')}d",
        },
        {
            "type": "mrkdwn",
            "text": f"*Refund history*\n{customer.get('refunds_90d', 0)} in 90d · "
            f"{customer.get('open_disputes', 0)} open disputes",
        },
    ]
    return {
        "blocks": [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": "Refund approval needed"},
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*{approval.request.get('reason', 'refund')}* — "
                    f"gate: `{reasons}`",
                },
            },
            {"type": "section", "fields": fields},
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f"policy {approval.request.get('policy_id', '')} · "
                        f"approval `{approval.approval_id[:8]}` · "
                        f"expires in {max(0, approval.expires_at - time.time()) / 3600:.0f}h",
                    }
                ],
            },
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "action_id": ACTION_APPROVE,
                        "style": "primary",
                        "text": {"type": "plain_text", "text": "Approve"},
                        "value": f"{approval.approval_id}|{approval.token}",
                    },
                    {
                        "type": "button",
                        "action_id": ACTION_REJECT,
                        "style": "danger",
                        "text": {"type": "plain_text", "text": "Reject"},
                        "value": f"{approval.approval_id}|{approval.token}",
                    },
                ],
            },
        ]
    }


def parse_action(payload: dict[str, Any]) -> tuple[str, str, str, str]:
    """Return (approval_id, decision, token, actor) from a Slack interaction payload."""
    actions = payload.get("actions") or []
    if not actions:
        raise ValueError("slack payload has no actions")
    action = actions[0]
    action_id = action.get("action_id")
    decision = "APPROVED" if action_id == ACTION_APPROVE else "REJECTED"
    if action_id not in (ACTION_APPROVE, ACTION_REJECT):
        raise ValueError(f"unexpected action_id: {action_id}")

    try:
        approval_id, token = str(action.get("value", "")).split("|", 1)
    except ValueError as exc:
        raise ValueError("malformed action value") from exc

    user = payload.get("user") or {}
    raw_actor = user.get("username") or user.get("name") or user.get("id") or "slack-user"
    # The actor lands in the audit trail; do not let it carry control characters.
    actor = re.sub(r"[\x00-\x1f\x7f]", "", str(raw_actor)).strip()[:64] or "slack-user"
    return approval_id, decision, token, actor
