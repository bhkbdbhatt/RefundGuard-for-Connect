import unittest

from refundguard.policy import (
    ALLOW,
    DENY,
    ESCALATE,
    PolicyError,
    evaluate,
    load_policy,
    money,
)
from tests.support import POLICY, customer, refund


class EvaluateTests(unittest.TestCase):
    def test_allow_within_envelope(self):
        decision = evaluate(POLICY, refund(amount_cents=3900), customer())
        self.assertEqual(decision.decision, ALLOW)
        self.assertEqual(decision.expected_loss_cents, 3900)
        self.assertIn("within_auto_envelope", decision.reasons)

    def test_escalate_new_customer(self):
        decision = evaluate(POLICY, refund(amount_cents=8900), customer(tenure_days=12))
        self.assertEqual(decision.decision, ESCALATE)
        self.assertAlmostEqual(decision.risk_multiplier, 1.5)
        self.assertTrue(any("tenure_below_auto_min" in r for r in decision.reasons))

    def test_escalate_above_auto_amount(self):
        decision = evaluate(POLICY, refund(amount_cents=30000), customer())
        self.assertEqual(decision.decision, ESCALATE)
        self.assertTrue(any("amount_above_auto_cap" in r for r in decision.reasons))

    def test_escalate_repeat_refunds(self):
        decision = evaluate(
            POLICY, refund(amount_cents=2000), customer(refunds_90d=3)
        )
        self.assertEqual(decision.decision, ESCALATE)
        self.assertTrue(any("refund_frequency" in r for r in decision.reasons))

    def test_deny_currency_mismatch(self):
        decision = evaluate(POLICY, refund(currency="EUR"), customer())
        self.assertEqual(decision.decision, DENY)
        self.assertTrue(any("currency_mismatch" in r for r in decision.reasons))

    def test_deny_single_amount_ceiling(self):
        decision = evaluate(POLICY, refund(amount_cents=600000), customer())
        self.assertEqual(decision.decision, DENY)
        self.assertTrue(any("single_amount_ceiling" in r for r in decision.reasons))

    def test_deny_blocked_reason(self):
        decision = evaluate(POLICY, refund(reason="buyer_remorse"), customer())
        self.assertEqual(decision.decision, DENY)
        self.assertTrue(any("blocked_reason" in r for r in decision.reasons))

    def test_deny_abuse_ceiling(self):
        decision = evaluate(POLICY, refund(), customer(refunds_90d=12))
        self.assertEqual(decision.decision, DENY)
        self.assertTrue(any("abuse_ceiling" in r for r in decision.reasons))

    def test_deny_expected_loss_above_threshold(self):
        decision = evaluate(POLICY, refund(amount_cents=400000), customer())
        self.assertEqual(decision.decision, DENY)
        self.assertTrue(any("expected_loss_above_deny" in r for r in decision.reasons))

    def test_multiplier_is_capped(self):
        decision = evaluate(
            POLICY,
            refund(amount_cents=100),
            customer(refunds_90d=9, open_disputes=1, tenure_days=1, sentiment="negative"),
        )
        self.assertLessEqual(decision.risk_multiplier, 25.0)
        self.assertTrue(any("capped" in f for f in decision.risk_factors))

    def test_rejects_bad_amount(self):
        with self.assertRaises(PolicyError):
            evaluate(POLICY, refund(amount_cents=0), customer())
        with self.assertRaises(PolicyError):
            evaluate(POLICY, refund(amount_cents="not-a-number"), customer())

    def test_load_policy_rejects_missing_sections(self):
        with self.assertRaises(PolicyError):
            load_policy({"id": "x"})

    def test_money_formatting(self):
        self.assertEqual(money(123456), "$1,234.56")
        self.assertEqual(money(-5), "-$0.05")


if __name__ == "__main__":
    unittest.main()
