"""Approval storage.

`MemoryStore` is the reference implementation and what the local demo uses. The
deployed adapter (`refundguard/dynamo.py`) implements the same surface against
DynamoDB. Keeping the interface small is deliberate: a policy layer that grows a
storage abstraction with twenty methods is a policy layer nobody will trust.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

from . import tokens
from .audit import AuditLog
from .policy import Decision

PENDING = "PENDING"
APPROVED = "APPROVED"
REJECTED = "REJECTED"


class AlreadyResolved(RuntimeError):
    """Raised when an approval is resolved twice."""


class Unauthorized(PermissionError):
    """Raised when an approval token is missing, forged, or expired."""


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass
class Approval:
    approval_id: str
    request_id: str
    contact_id: str
    decision_id: str
    idempotency_key: str
    status: str
    amount_cents: int
    currency: str
    expected_loss_cents: int
    customer: dict[str, Any]
    request: dict[str, Any]
    reasons: list[str]
    required_role: str
    created_at: str
    token: str
    expires_at: int
    resolved_at: str | None = None
    resolved_by: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "Approval":
        fields = {f for f in Approval.__dataclass_fields__}
        return Approval(**{k: v for k, v in data.items() if k in fields})


def new_approval(
    decision: Decision,
    contact_id: str,
    secret: str,
    ttl: int = 86_400,
) -> Approval:
    expires_at = int(time.time() + ttl)
    return Approval(
        approval_id=uuid.uuid4().hex,
        request_id=str(decision.request.get("request_id")),
        contact_id=contact_id,
        decision_id=decision.decision_id,
        idempotency_key=f"{contact_id}:{decision.request.get('request_id')}",
        status=PENDING,
        amount_cents=decision.amount_cents,
        currency=decision.currency,
        expected_loss_cents=decision.expected_loss_cents,
        customer=decision.customer,
        request=decision.request,
        reasons=decision.reasons,
        required_role=decision.required_role or "supervisor",
        created_at=decision.created_at,
        token=tokens.sign_token(secret, str(decision.request.get("request_id")), expires_at),
        expires_at=expires_at,
    )


class MemoryStore:
    """In-process store. Reference implementation for the local demo."""

    def __init__(self, audit: AuditLog, secret: str):
        self.audit = audit
        self.secret = secret
        self._approvals: dict[str, Approval] = {}
        self._by_key: dict[str, str] = {}
        self._decisions: dict[str, Decision] = {}
        self._lock = threading.RLock()

    # -- decisions ---------------------------------------------------------
    def record_decision(self, decision: Decision) -> dict[str, Any]:
        with self._lock:
            self._decisions[decision.decision_id] = decision
            return self.audit.append("decision", decision.to_dict())

    def find_decision(self, idempotency_key: str) -> Decision | None:
        with self._lock:
            approval_id = self._by_key.get(idempotency_key)
            if approval_id is None:
                return None
            approval = self._approvals.get(approval_id)
            if approval is None:
                return None
            return self._decisions.get(approval.decision_id)

    # -- approvals ---------------------------------------------------------
    def create_approval(self, approval: Approval) -> Approval:
        with self._lock:
            existing_id = self._by_key.get(approval.idempotency_key)
            if existing_id:
                return self._approvals[existing_id]
            self._approvals[approval.approval_id] = approval
            self._by_key[approval.idempotency_key] = approval.approval_id
            self.audit.append("approval_requested", approval.to_dict())
            return approval

    def get_approval(self, approval_id: str) -> Approval | None:
        with self._lock:
            return self._approvals.get(approval_id)

    def find_approval_by_key(self, idempotency_key: str) -> Approval | None:
        with self._lock:
            approval_id = self._by_key.get(idempotency_key)
            return self._approvals.get(approval_id) if approval_id else None

    def list_pending(self, now: int | None = None) -> list[Approval]:
        current = int(now if now is not None else time.time())
        with self._lock:
            return [
                a
                for a in self._approvals.values()
                if a.status == PENDING and a.expires_at >= current
            ]

    def resolve(
        self,
        approval_id: str,
        decision: str,
        actor: str,
        token: str,
        now: int | None = None,
    ) -> Approval:
        decision = decision.upper()
        if decision not in (APPROVED, REJECTED):
            raise ValueError("decision must be APPROVED or REJECTED")
        with self._lock:
            approval = self._approvals.get(approval_id)
            if approval is None:
                raise KeyError(approval_id)
            if approval.status != PENDING:
                raise AlreadyResolved(
                    f"approval {approval_id} already {approval.status}"
                )
            if not tokens.verify_token(
                self.secret, approval.request_id, token, now=now
            ):
                raise Unauthorized("invalid or expired approval token")
            approval.status = decision
            approval.resolved_at = _utcnow()
            approval.resolved_by = actor
            self.audit.append(
                "approval_resolved",
                {
                    "approval_id": approval.approval_id,
                    "request_id": approval.request_id,
                    "decision_id": approval.decision_id,
                    "status": decision,
                    "actor": actor,
                },
            )
            return approval

    def counts(self) -> dict[str, int]:
        with self._lock:
            pending = len([a for a in self._approvals.values() if a.status == PENDING])
            return {
                "decisions": len(self._decisions),
                "pending": pending,
                "approvals": len(self._approvals),
            }
