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


if __name__ == "__main__":
    unittest.main()
