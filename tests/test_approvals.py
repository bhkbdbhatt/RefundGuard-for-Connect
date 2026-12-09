import hashlib
import hmac
import time
import unittest

from refundguard import tokens
from refundguard.audit import AuditLog
from refundguard.policy import evaluate
from refundguard.slack import parse_action
from refundguard.store import (
    APPROVED,
    AlreadyResolved,
    MemoryStore,
    PENDING,
    REJECTED,
    Unauthorized,
    new_approval,
)
from tests.support import POLICY, customer, refund

SECRET = "test-secret"


def slack_signature(secret: str, timestamp: str, body: str) -> str:
    base = f"v0:{timestamp}:{body}".encode("utf-8")
    return "v0=" + hmac.new(secret.encode("utf-8"), base, hashlib.sha256).hexdigest()


class TokenTests(unittest.TestCase):
    def test_roundtrip(self):
        token = tokens.sign_token(SECRET, "req-1", ttl=60)
        self.assertTrue(tokens.verify_token(SECRET, "req-1", token))
        self.assertFalse(tokens.verify_token(SECRET, "req-2", token))
        self.assertFalse(tokens.verify_token("other", "req-1", token))

    def test_expiry(self):
        token = tokens.sign_token(SECRET, "req-1", expires_at=int(time.time()) - 1)
        self.assertFalse(tokens.verify_token(SECRET, "req-1", token))

    def test_forged(self):
        self.assertFalse(tokens.verify_token(SECRET, "req-1", "9999999999.deadbeef"))
        self.assertFalse(tokens.verify_token(SECRET, "req-1", "not-a-token"))

    def test_slack_signature(self):
        ts = str(int(time.time()))
        body = "payload=%7B%7D"
        sig = slack_signature(SECRET, ts, body)
        self.assertTrue(tokens.verify_slack_signature(SECRET, ts, body, sig))
        self.assertFalse(tokens.verify_slack_signature(SECRET, ts, body, "v0=bad"))
        old = str(int(time.time()) - 4000)
        self.assertFalse(
            tokens.verify_slack_signature(SECRET, old, body, slack_signature(SECRET, old, body))
        )


class ApprovalStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore(AuditLog(), SECRET)
        self.decision = evaluate(POLICY, refund(amount_cents=30000), customer())
        self.approval = self.store.create_approval(
            new_approval(self.decision, "cus-1", SECRET)
        )

    def test_created_pending(self):
        self.assertEqual(self.approval.status, PENDING)
        self.assertEqual(len(self.store.list_pending()), 1)

    def test_create_is_idempotent(self):
        again = self.store.create_approval(new_approval(self.decision, "cus-1", SECRET))
        self.assertEqual(again.approval_id, self.approval.approval_id)

    def test_resolve_approve(self):
        resolved = self.store.resolve(
            self.approval.approval_id, "APPROVED", "sup-1", self.approval.token
        )
        self.assertEqual(resolved.status, APPROVED)
        self.assertEqual(resolved.resolved_by, "sup-1")
        self.assertEqual(len(self.store.list_pending()), 0)

    def test_resolve_twice_raises(self):
        self.store.resolve(
            self.approval.approval_id, "REJECTED", "sup-1", self.approval.token
        )
        with self.assertRaises(AlreadyResolved):
            self.store.resolve(
                self.approval.approval_id, "APPROVED", "sup-1", self.approval.token
            )

    def test_bad_token_raises(self):
        with self.assertRaises(Unauthorized):
            self.store.resolve(
                self.approval.approval_id, "APPROVED", "sup-1", "1.deadbeef"
            )
        self.assertEqual(self.store.get_approval(self.approval.approval_id).status, PENDING)

    def test_audit_records_resolution(self):
        self.store.resolve(
            self.approval.approval_id, "APPROVED", "sup-1", self.approval.token
        )
        types = [r["type"] for r in self.store.audit.records()]
        self.assertEqual(types, ["approval_requested", "approval_resolved"])

    def test_approval_carries_risk_breakdown(self):
        self.assertIsInstance(self.approval.risk_multiplier, float)
        self.assertIsInstance(self.approval.risk_factors, list)

    def test_token_is_bound_to_one_approval(self):
        other_decision = evaluate(
            POLICY, refund(amount_cents=30000, request_id="r2"), customer()
        )
        other = self.store.create_approval(
            new_approval(other_decision, "cus-1", SECRET)
        )
        with self.assertRaises(Unauthorized):
            self.store.resolve(
                other.approval_id, "APPROVED", "sup-1", self.approval.token
            )
        self.assertEqual(self.store.get_approval(other.approval_id).status, PENDING)

    def test_audit_never_stores_approval_tokens(self):
        records = [
            r for r in self.store.audit.records() if r["type"] == "approval_requested"
        ]
        self.assertTrue(records)
        self.assertNotIn("token", records[0]["payload"])

    def test_counts_exclude_expired_from_pending(self):
        self.store.create_approval(new_approval(self.decision, "cus-2", SECRET, ttl=-5))
        self.assertEqual(len(self.store.list_pending()), 1)
        counts = self.store.counts()
        self.assertEqual(counts["pending"], 1)
        self.assertEqual(counts["expired"], 1)
        self.assertEqual(counts["approvals"], 2)

    def test_counts_track_resolution_and_latency(self):
        self.store.resolve(
            self.approval.approval_id, "REJECTED", "sup-1", self.approval.token
        )
        counts = self.store.counts()
        self.assertEqual(counts["pending"], 0)
        self.assertEqual(counts["rejected"], 1)
        self.assertIsNotNone(counts["median_approval_seconds"])


class SlackParseTests(unittest.TestCase):
    def test_parse_approve(self):
        approval_id, decision, token, actor = parse_action(
            {
                "actions": [
                    {"action_id": "refundguard_approve", "value": "abc|123.sig"}
                ],
                "user": {"username": "sam"},
            }
        )
        self.assertEqual((approval_id, decision, token, actor), ("abc", APPROVED, "123.sig", "sam"))

    def test_parse_reject(self):
        _, decision, _, _ = parse_action(
            {"actions": [{"action_id": "refundguard_reject", "value": "abc|tok"}]}
        )
        self.assertEqual(decision, REJECTED)

    def test_parse_rejects_unknown_action(self):
        with self.assertRaises(ValueError):
            parse_action({"actions": [{"action_id": "nope", "value": "a|b"}]})


if __name__ == "__main__":
    unittest.main()
