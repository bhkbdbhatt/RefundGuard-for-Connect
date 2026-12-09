"""Approval storage.

`MemoryStore` is the reference implementation and what the local demo uses. It rebuilds
its view from the audit log on start, so a restart keeps the ledger and queue. The
deployed adapter (documented in `docs/DEPLOY.md`) implements the same surface against
DynamoDB. Keeping the interface small is deliberate: a policy layer that grows a
storage abstraction with twenty methods is a policy layer nobody will trust.
"""

from __future__ import annotations

import statistics
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from . import tokens
from .audit import AuditLog
from .policy import ALLOW, DENY, ESCALATE, Decision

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
    risk_multiplier: float = 1.0
    risk_factors: list[str] = field(default_factory=list)
    resolved_at: str | None = None
    resolved_by: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_audit_dict(self) -> dict[str, Any]:
        """Audit-safe view: the token is a bearer capability, never evidence.

        Exporting the audit log must not hand a reader the ability to approve a
        pending refund. Tokens are recomputed from (approval_id, expiry, secret)
        when state is rebuilt, so nothing is lost by omitting them here.
        """
        data = asdict(self)
        data.pop("token", None)
        return data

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
    approval_id = uuid.uuid4().hex
    return Approval(
        approval_id=approval_id,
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
        # Bound to the approval, not the refund request: a token for one approval
        # must not authorize another that happens to share a request id.
        token=tokens.sign_token(secret, approval_id, expires_at),
        expires_at=expires_at,
        risk_multiplier=decision.risk_multiplier,
        risk_factors=list(decision.risk_factors),
    )


class MemoryStore:
    """In-process store. Reference implementation for the local demo."""

    def __init__(self, audit: AuditLog, secret: str):
        self.audit = audit
        self.secret = secret
        self._approvals: dict[str, Approval] = {}
        self._by_key: dict[str, str] = {}
        self._decisions: dict[str, Decision] = {}
        self._decisions_by_key: dict[str, str] = {}
        self._ledger: list[dict[str, Any]] = []
        self._lock = threading.RLock()
        self._replay_audit()

    def _replay_audit(self) -> None:
        """Rebuild state from the audit log.

        The log is the source of truth. Without this, a restart shows an intact
        audit chain next to an empty ledger — which is exactly the kind of
        inconsistency the product exists to prevent.
        """
        for record in self.audit.records():
            type_ = record.get("type")
            payload = record.get("payload") or {}
            if type_ == "decision":
                try:
                    decision = Decision.from_dict(payload)
                except TypeError:
                    continue
                self._decisions[decision.decision_id] = decision
                self._decisions_by_key[self._decision_key(decision)] = decision.decision_id
                self._ledger.append(
                    {
                        **payload,
                        "seq": record.get("seq"),
                        "hash": record.get("hash"),
                        "ts": record.get("ts"),
                    }
                )
            elif type_ == "approval_requested":
                data = dict(payload)
                try:
                    # Old records may carry a token signed over the request id;
                    # recompute the capability from the approval id so the scheme
                    # is consistent and no bearer token is trusted from disk.
                    data["token"] = tokens.sign_token(
                        self.secret,
                        str(data["approval_id"]),
                        int(data["expires_at"]),
                    )
                    approval = Approval.from_dict(data)
                except (KeyError, TypeError, ValueError):
                    continue
                self._approvals[approval.approval_id] = approval
                self._by_key[approval.idempotency_key] = approval.approval_id
            elif type_ == "approval_resolved":
                approval = self._approvals.get(str(payload.get("approval_id")))
                if approval is not None:
                    approval.status = str(payload.get("status", approval.status))
                    approval.resolved_by = payload.get("actor")
                    approval.resolved_at = record.get("ts")

    # -- decisions ---------------------------------------------------------
    def record_decision(self, decision: Decision) -> dict[str, Any]:
        with self._lock:
            audit_record = self.audit.append("decision", decision.to_dict())
            self._decisions[decision.decision_id] = decision
            self._decisions_by_key[self._decision_key(decision)] = decision.decision_id
            self._ledger.append(
                {
                    **decision.to_dict(),
                    "seq": audit_record["seq"],
                    "hash": audit_record["hash"],
                    "ts": audit_record["ts"],
                }
            )
            return audit_record

    @staticmethod
    def _decision_key(decision: Decision) -> str:
        return f"{decision.request.get('contact_id')}:{decision.request.get('request_id')}"

    def find_decision(self, idempotency_key: str) -> Decision | None:
        """Idempotency applies to every verdict, not just escalations.

        A retried EXECUTE must not refund twice; a retried BLOCK must not create a
        second audit record for the same request.
        """
        with self._lock:
            decision_id = self._decisions_by_key.get(idempotency_key)
            return self._decisions.get(decision_id) if decision_id else None

    def list_decisions(
        self,
        decision: str | None = None,
        limit: int = 50,
        before: int | None = None,
        after: int | None = None,
    ) -> tuple[list[dict[str, Any]], int, int | None]:
        """Return (page, total matching filter, next_before) newest first."""
        with self._lock:
            matching = [
                r for r in self._ledger if decision is None or r["decision"] == decision
            ]
            ordered = sorted(matching, key=lambda r: r["seq"], reverse=True)
            if before is not None:
                ordered = [r for r in ordered if r["seq"] < before]
            if after is not None:
                ordered = [r for r in ordered if r["seq"] > after]
            page = ordered[:limit]
            next_before = page[-1]["seq"] if len(ordered) > limit else None
            return page, len(matching), next_before

    # -- approvals ---------------------------------------------------------
    def create_approval(self, approval: Approval) -> Approval:
        with self._lock:
            existing_id = self._by_key.get(approval.idempotency_key)
            if existing_id:
                return self._approvals[existing_id]
            self._approvals[approval.approval_id] = approval
            self._by_key[approval.idempotency_key] = approval.approval_id
            self.audit.append("approval_requested", approval.to_audit_dict())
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
                self.secret, approval.approval_id, token, now=now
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

    def counts(self, now: int | None = None) -> dict[str, Any]:
        """Metrics for the dashboard. `pending` matches `list_pending` (not expired)."""
        current = int(now if now is not None else time.time())
        with self._lock:
            decisions = len(self._ledger)
            by_verdict = {ALLOW: 0, ESCALATE: 0, DENY: 0}
            blocked_cents = 0
            for record in self._ledger:
                verdict = record["decision"]
                if verdict in by_verdict:
                    by_verdict[verdict] += 1
                if verdict == DENY:
                    blocked_cents += int(record["amount_cents"])

            active_pending = [
                a
                for a in self._approvals.values()
                if a.status == PENDING and a.expires_at >= current
            ]
            expired = len(
                [
                    a
                    for a in self._approvals.values()
                    if a.status == PENDING and a.expires_at < current
                ]
            )
            resolved = [a for a in self._approvals.values() if a.status != PENDING]
            latencies = [
                ms
                for ms in (_latency_seconds(a) for a in resolved)
                if ms is not None
            ]
            return {
                "decisions": decisions,
                "by_verdict": by_verdict,
                "pending": len(active_pending),
                "expired": expired,
                "approvals": len(self._approvals),
                "approved": len([a for a in resolved if a.status == APPROVED]),
                "rejected": len([a for a in resolved if a.status == REJECTED]),
                "amount_pending_cents": sum(a.amount_cents for a in active_pending),
                "amount_blocked_cents": blocked_cents,
                "auto_approve_rate": (
                    round(by_verdict[ALLOW] / decisions, 4) if decisions else 0.0
                ),
                "median_approval_seconds": (
                    round(statistics.median(latencies), 1) if latencies else None
                ),
            }


def _parse_ts(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _latency_seconds(approval: Approval) -> float | None:
    start = _parse_ts(approval.created_at)
    end = _parse_ts(approval.resolved_at)
    if start is None or end is None:
        return None
    return max(0.0, end - start)
