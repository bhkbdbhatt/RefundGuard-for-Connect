import os
import tempfile
import time
import unittest

from refundguard.audit import AuditLog
from refundguard.intercept import Context, LogNotifier, process
from refundguard.store import MemoryStore
from tests.support import POLICY, customer, refund

SECRET = "test-secret"


def build_ctx() -> Context:
    audit = AuditLog()
    return Context(
        policy=POLICY,
        store=MemoryStore(audit, SECRET),
        secret=SECRET,
        notifier=LogNotifier(),
        audit=audit,
    )


def event(**customer_over):
    return {
        "contact_id": "cus-1",
        "customer": customer(**customer_over),
        "refund": refund(),
    }


class InterceptTests(unittest.TestCase):
    def test_allow_returns_execute(self):
        ctx = build_ctx()
        result = process(event(), ctx)
        self.assertEqual(result["decision"], "ALLOW")
        self.assertEqual(result["action"], "EXECUTE")
        self.assertNotIn("approval", result)
        self.assertFalse(result["replay"])

    def test_escalate_returns_pause_and_creates_approval(self):
        ctx = build_ctx()
        result = process(event(tenure_days=5), ctx)
        self.assertEqual(result["decision"], "ESCALATE")
        self.assertEqual(result["action"], "PAUSE")
        self.assertIn("approval", result)
        self.assertEqual(result["approval"]["status"], "PENDING")
        self.assertEqual(len(ctx.store.list_pending()), 1)
        self.assertEqual(len(ctx.notifier.sent), 1)
        self.assertIn("blocks", result["escalation"])

    def test_approval_expiry_follows_escalation_sla(self):
        ctx = build_ctx()
        before = int(time.time())
        result = process(event(tenure_days=5), ctx)
        ttl = result["approval"]["expires_at"] - before
        self.assertLessEqual(ttl, POLICY["escalation"]["sla_minutes"] * 60 + 2)
        self.assertGreater(ttl, 0)

    def test_deny_returns_block(self):
        ctx = build_ctx()
        result = process(
            {"contact_id": "cus-1", "customer": customer(), "refund": refund(reason="buyer_remorse")},
            ctx,
        )
        self.assertEqual(result["decision"], "DENY")
        self.assertEqual(result["action"], "BLOCK")
        self.assertNotIn("approval", result)

    def test_replay_is_idempotent(self):
        ctx = build_ctx()
        first = process(event(tenure_days=5), ctx)
        second = process(event(tenure_days=5), ctx)
        self.assertTrue(second["replay"])
        self.assertEqual(first["decision_id"], second["decision_id"])
        self.assertEqual(len(ctx.store.list_pending()), 1)
        self.assertEqual(len(ctx.notifier.sent), 1)

    def test_replay_is_idempotent_for_deny(self):
        ctx = build_ctx()
        denied = {"contact_id": "cus-1", "customer": customer(), "refund": refund(reason="buyer_remorse")}
        first = process(denied, ctx)
        second = process(denied, ctx)
        self.assertEqual(first["decision"], "DENY")
        self.assertTrue(second["replay"])
        self.assertEqual(first["decision_id"], second["decision_id"])
        decisions = [r for r in ctx.audit.records() if r["type"] == "decision"]
        self.assertEqual(len(decisions), 1)

    def test_audit_has_decision_and_approval_records(self):
        ctx = build_ctx()
        result = process(event(tenure_days=5), ctx)
        self.assertIn("audit", result)
        types = [r["type"] for r in ctx.audit.records()]
        self.assertEqual(types, ["decision", "approval_requested"])
        ok, detail = ctx.audit.verify()
        self.assertTrue(ok, detail)

    def test_requires_contact_and_request_ids(self):
        ctx = build_ctx()
        with self.assertRaises(ValueError):
            process({"customer": {}, "refund": refund()}, ctx)
        with self.assertRaises(ValueError):
            process({"contact_id": "c", "customer": {}, "refund": {}}, ctx)

    def test_state_rehydrates_from_audit_after_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "audit.jsonl")
            audit = AuditLog(path)
            ctx = Context(
                policy=POLICY,
                store=MemoryStore(audit, SECRET),
                secret=SECRET,
                notifier=LogNotifier(),
                audit=audit,
            )
            first = process(event(tenure_days=5), ctx)
            pending = ctx.store.list_pending()[0]

            restarted_audit = AuditLog(path)
            restarted = MemoryStore(restarted_audit, SECRET)
            counts = restarted.counts()
            self.assertEqual(counts["decisions"], 1)
            self.assertEqual(counts["pending"], 1)
            self.assertEqual(len(restarted.list_decisions()[0]), 1)

            prior = restarted.find_decision("cus-1:r1")
            self.assertIsNotNone(prior)
            self.assertEqual(prior.decision_id, first["decision_id"])

            # Signed approvals survive the restart and stay single-use.
            restored = restarted.list_pending()[0]
            self.assertEqual(restored.approval_id, pending.approval_id)
            resolved = restarted.resolve(
                restored.approval_id, "APPROVED", "sup-1", restored.token
            )
            self.assertEqual(resolved.status, "APPROVED")

            third = MemoryStore(AuditLog(path), SECRET)
            self.assertEqual(third.counts()["pending"], 0)
            self.assertEqual(third.get_approval(restored.approval_id).resolved_by, "sup-1")


if __name__ == "__main__":
    unittest.main()
