import json
import os
import tempfile
import threading
import unittest
from unittest import mock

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


class SignedHeadTests(unittest.TestCase):
    def test_signed_head_detects_tail_truncation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "audit.jsonl")
            log = AuditLog(path, secret="s3cret")
            for n in range(3):
                log.append("decision", {"n": n})
            self.assertTrue(log.verify()[0])

            with open(path, "r", encoding="utf-8") as fh:
                lines = fh.readlines()
            with open(path, "w", encoding="utf-8") as fh:
                fh.writelines(lines[:-1])

            reopened = AuditLog(path, secret="s3cret")
            ok, detail = reopened.verify()
            self.assertFalse(ok)
            self.assertIn("signed head", detail)

    def test_signed_head_detects_forged_anchor(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "audit.jsonl")
            log = AuditLog(path, secret="s3cret")
            log.append("decision", {"n": 1})
            head = path + ".head"
            with open(head, "r", encoding="utf-8") as fh:
                anchor = json.load(fh)
            anchor["seq"] = 99
            with open(head, "w", encoding="utf-8") as fh:
                json.dump(anchor, fh)

            reopened = AuditLog(path, secret="s3cret")
            ok, detail = reopened.verify()
            self.assertFalse(ok)
            self.assertIn("MAC", detail)
            with self.assertRaises(RuntimeError):
                reopened.append("decision", {"n": 2})

    def test_unanchored_history_is_reported_and_then_anchored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "audit.jsonl")
            old = AuditLog(path)  # no secret -> no signed head
            old.append("decision", {"n": 1})

            adopted = AuditLog(path, secret="s3cret")
            ok, detail = adopted.verify()
            self.assertTrue(ok, detail)
            self.assertIn("no signed head", detail)

            adopted.append("decision", {"n": 2})
            ok, detail = adopted.verify()
            self.assertTrue(ok, detail)
            self.assertIn("chain intact", detail)

            self.assertTrue(os.path.exists(path + ".head"))


class AnchorDurabilityTests(unittest.TestCase):
    """The signed head must survive readers, and a failed anchor write must not poison the log."""

    def test_failed_anchor_write_rolls_back_the_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "audit.jsonl")
            log = AuditLog(path, secret="s3cret")
            log.append("decision", {"n": 1})
            with open(path, "rb") as fh:
                before = fh.read()

            with mock.patch.object(log, "_write_anchor", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    log.append("decision", {"n": 2})

            with open(path, "rb") as fh:
                self.assertEqual(fh.read(), before, "partial record left on disk")
            self.assertEqual(log.records()[-1]["seq"], 1)

            # The failed append must leave the object usable.
            record = log.append("decision", {"n": 3})
            self.assertEqual(record["seq"], 2)
            ok, detail = log.verify()
            self.assertTrue(ok, detail)

    def test_transient_replace_error_is_retried(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "audit.jsonl")
            real_replace = os.replace
            attempts = {"n": 0}

            def flaky(src, dst):
                if str(dst).endswith(".head") and attempts["n"] == 0:
                    attempts["n"] += 1
                    raise PermissionError("sharing violation")
                return real_replace(src, dst)

            log = AuditLog(path, secret="s3cret")
            with mock.patch("refundguard.audit.os.replace", side_effect=flaky):
                log.append("decision", {"n": 1})

            self.assertEqual(attempts["n"], 1)
            ok, detail = log.verify()
            self.assertTrue(ok, detail)

    def test_verify_does_not_race_appends(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "audit.jsonl")
            log = AuditLog(path, secret="s3cret")
            log.append("decision", {"n": 0})

            errors = []
            stop = threading.Event()

            def reader():
                while not stop.is_set():
                    try:
                        log.verify()
                    except Exception as exc:  # noqa: BLE001 - surfaced as a test failure
                        errors.append(exc)
                        return

            thread = threading.Thread(target=reader, daemon=True)
            thread.start()
            try:
                for n in range(40):
                    log.append("decision", {"n": n})
            finally:
                stop.set()
                thread.join(timeout=5)

            self.assertEqual(errors, [], f"verify raised during append: {errors}")
            ok, detail = log.verify()
            self.assertTrue(ok, detail)


if __name__ == "__main__":
    unittest.main()
