import json
import os
import tempfile
import unittest

from refundguard.audit import AuditLog, GENESIS


class AuditTests(unittest.TestCase):
    def test_append_and_verify(self):
        log = AuditLog(clock=lambda: "2026-12-09T00:00:00Z")
        log.append("decision", {"amount_cents": 100})
        log.append("decision", {"amount_cents": 200})
        ok, detail = log.verify()
        self.assertTrue(ok, detail)
        self.assertIn("2 records", detail)

    def test_hash_links_are_chained(self):
        log = AuditLog()
        log.append("decision", {"n": 1})
        log.append("decision", {"n": 2})
        records = log.records()
        self.assertEqual(records[0]["prev_hash"], GENESIS)
        self.assertEqual(records[1]["prev_hash"], records[0]["hash"])
        self.assertNotEqual(records[0]["hash"], records[1]["hash"])

    def test_tamper_is_detected(self):
        log = AuditLog()
        log.append("decision", {"amount_cents": 100})
        log.append("decision", {"amount_cents": 5000})
        records = log.records()
        records[1]["payload"]["amount_cents"] = 1
        ok, detail = log.verify(records)
        self.assertFalse(ok)
        self.assertIn("tampered", detail)

    def test_reordering_is_detected(self):
        log = AuditLog()
        for n in range(3):
            log.append("decision", {"n": n})
        records = log.records()
        records[1], records[2] = records[2], records[1]
        ok, _ = log.verify(records)
        self.assertFalse(ok)

    def test_truncation_is_detected(self):
        log = AuditLog()
        for n in range(3):
            log.append("decision", {"n": n})
        records = log.records()[:-1]
        records[1]["seq"] = 99  # simulate a rewritten sequence
        ok, _ = log.verify(records)
        self.assertFalse(ok)

    def test_persistence_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "audit.jsonl")
            log = AuditLog(path)
            log.append("decision", {"n": 1})
            log.append("decision", {"n": 2})

            reopened = AuditLog(path)
            ok, detail = reopened.verify()
            self.assertTrue(ok, detail)
            record = reopened.append("approval_requested", {"n": 3})
            self.assertEqual(record["seq"], 3)
            self.assertTrue(reopened.verify()[0])

    def test_export_is_parseable(self):
        log = AuditLog()
        log.append("decision", {"n": 1})
        lines = [line for line in log.export_jsonl().splitlines() if line]
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["seq"], 1)


if __name__ == "__main__":
    unittest.main()
