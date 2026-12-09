import hashlib
import hmac
import json
import socket
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from refundguard.audit import AuditLog
from refundguard.intercept import Context, LogNotifier
from refundguard.server import MAX_BODY_BYTES, build_handler
from refundguard.store import MemoryStore
from tests.support import POLICY, customer, refund

SECRET = "test-secret"
SLACK_SECRET = "slack-signing-secret"


def slack_signature(secret: str, timestamp: str, body: str) -> str:
    base = f"v0:{timestamp}:{body}".encode("utf-8")
    return "v0=" + hmac.new(secret.encode("utf-8"), base, hashlib.sha256).hexdigest()


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.audit = AuditLog()
        self.ctx = Context(
            policy=POLICY,
            store=MemoryStore(self.audit, SECRET),
            secret=SECRET,
            notifier=LogNotifier(),
            audit=self.audit,
        )
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), build_handler(self.ctx, scenarios=[]))
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def call(self, method, path, body=None, headers=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=data, method=method
        )
        if body is not None:
            request.add_header("Content-Type", "application/json")
        for name, value in (headers or {}).items():
            request.add_header(name, value)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read(), response.headers
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), exc.headers

    def simulate(self, request_id="r1", refund_over=None, **customer_over):
        body = {
            "contact_id": "cus-1",
            "customer": customer(**customer_over),
            "refund": refund(request_id=request_id, **(refund_over or {})),
        }
        status, raw, _ = self.call("POST", "/api/simulate", body)
        self.assertEqual(status, 200, raw)
        return json.loads(raw)

    def test_health(self):
        status, raw, _ = self.call("GET", "/health")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(raw)["ok"])

    def test_dashboard_served(self):
        status, raw, headers = self.call("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"RefundGuard", raw)

    def test_security_headers_and_csp_nonce(self):
        status, raw, headers = self.call("GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        csp = headers["Content-Security-Policy"]
        self.assertIn("default-src 'none'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        nonce = csp.split("script-src 'nonce-", 1)[1].split("'", 1)[0]
        self.assertIn(f'<script nonce="{nonce}">', raw.decode("utf-8"))
        self.assertNotIn("__CSP_NONCE__", raw.decode("utf-8"))

        _, _, json_headers = self.call("GET", "/health")
        self.assertEqual(json_headers["X-Frame-Options"], "DENY")
        self.assertIn("default-src 'none'", json_headers["Content-Security-Policy"])

    def test_oversized_body_is_rejected_before_read(self):
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as sock:
            sock.sendall(
                (
                    "POST /api/simulate HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{self.port}\r\n"
                    "Content-Type: application/json\r\n"
                    f"Content-Length: {MAX_BODY_BYTES + 1}\r\n"
                    "Connection: close\r\n\r\n"
                ).encode("ascii")
            )
            response = sock.recv(4096)
        self.assertIn(b" 413 ", response)

    def test_unexpected_error_does_not_leak_internals(self):
        original = self.ctx.store.list_decisions

        def boom(**kwargs):
            raise RuntimeError("C:\\secret\\path boom")

        self.ctx.store.list_decisions = boom
        try:
            with self.assertLogs("refundguard.server", level="ERROR"):
                status, raw, _ = self.call("GET", "/api/decisions")
        finally:
            self.ctx.store.list_decisions = original
        self.assertEqual(status, 500)
        self.assertNotIn(b"secret", raw)
        self.assertNotIn(b"RuntimeError", raw)
        self.assertEqual(json.loads(raw)["error"], "internal server error")

    def test_non_integer_limit_is_400(self):
        status, raw, _ = self.call("GET", "/api/decisions?limit=abc")
        self.assertEqual(status, 400)
        self.assertIn(b"limit", raw)

    def test_resolve_ignores_client_asserted_actor(self):
        result = self.simulate(tenure_days=5)
        _, raw, _ = self.call("GET", "/api/pending")
        approval = json.loads(raw)["approvals"][0]
        status, _, _ = self.call(
            "POST",
            f"/api/approvals/{approval['approval_id']}/resolve",
            {"decision": "APPROVED", "token": approval["token"], "actor": "attacker"},
        )
        self.assertEqual(status, 200)
        resolved = [r for r in self.audit.records() if r["type"] == "approval_resolved"]
        self.assertEqual(resolved[-1]["payload"]["actor"], "local-demo")

    def test_simulate_allow(self):
        result = self.simulate()
        self.assertEqual(result["action"], "EXECUTE")

    def test_escalate_then_resolve(self):
        result = self.simulate(tenure_days=5)
        self.assertEqual(result["action"], "PAUSE")
        approval = result["approval"]

        status, raw, _ = self.call("GET", "/api/pending")
        self.assertEqual(status, 200)
        pending = json.loads(raw)["approvals"]
        self.assertEqual(len(pending), 1)

        status, raw, _ = self.call(
            "POST",
            f"/api/approvals/{approval['approval_id']}/resolve",
            {"decision": "APPROVED", "token": pending[0]["token"], "actor": "sup"},
        )
        self.assertEqual(status, 200, raw)

        status, _, _ = self.call(
            "POST",
            f"/api/approvals/{approval['approval_id']}/resolve",
            {"decision": "APPROVED", "token": pending[0]["token"], "actor": "sup"},
        )
        self.assertEqual(status, 409)

    def test_forged_token_rejected(self):
        result = self.simulate(tenure_days=5)
        status, _, _ = self.call(
            "POST",
            f"/api/approvals/{result['approval']['approval_id']}/resolve",
            {"decision": "APPROVED", "token": "1.deadbeef", "actor": "attacker"},
        )
        self.assertEqual(status, 403)

    def test_slack_route_fails_closed_without_signing_secret(self):
        status, raw, _ = self.call("POST", "/slack/actions", {"actions": []})
        self.assertEqual(status, 503)
        self.assertIn(b"not configured", raw)

    def test_audit_export_and_verify(self):
        self.simulate(request_id="r1")
        self.simulate(request_id="r2", tenure_days=5)
        status, raw, _ = self.call("GET", "/api/audit/verify")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(raw)["ok"])

        status, raw, _ = self.call("GET", "/audit/export")
        self.assertEqual(status, 200)
        records = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line]
        ok, detail = self.audit.verify(records)
        self.assertTrue(ok, detail)

    def test_idempotent_allow_replays_without_duplicate_decision(self):
        first = self.simulate(request_id="r1")
        second = self.simulate(request_id="r1")
        self.assertFalse(first["replay"])
        self.assertTrue(second["replay"])
        self.assertEqual(first["decision_id"], second["decision_id"])

        _, raw, _ = self.call("GET", "/api/metrics")
        self.assertEqual(json.loads(raw)["decisions"], 1)

    def test_decision_ledger_filter_and_pagination(self):
        self.simulate(request_id="r1")
        self.simulate(request_id="r2", tenure_days=5)
        self.simulate(request_id="r3", refund_over={"reason": "buyer_remorse"})

        status, raw, _ = self.call("GET", "/api/decisions")
        self.assertEqual(status, 200)
        payload = json.loads(raw)
        self.assertEqual(payload["total"], 3)
        seqs = [r["seq"] for r in payload["decisions"]]
        self.assertEqual(seqs, sorted(seqs, reverse=True))
        self.assertIn("hash", payload["decisions"][0])

        status, raw, _ = self.call("GET", "/api/decisions?decision=DENY")
        denied = json.loads(raw)
        self.assertEqual(denied["total"], 1)
        self.assertEqual(denied["decisions"][0]["decision"], "DENY")

        status, raw, _ = self.call("GET", "/api/decisions?limit=2")
        page = json.loads(raw)
        self.assertEqual(len(page["decisions"]), 2)
        self.assertIsNotNone(page["next_before"])

        status, raw, _ = self.call(
            "GET", f"/api/decisions?limit=2&before={page['next_before']}"
        )
        older = json.loads(raw)
        self.assertEqual(len(older["decisions"]), 1)
        self.assertIsNone(older["next_before"])

    def test_decisions_rejects_unknown_verdict(self):
        status, _, _ = self.call("GET", "/api/decisions?decision=MAYBE")
        self.assertEqual(status, 400)

    def test_metrics_breakdown(self):
        self.simulate(request_id="r1")
        self.simulate(request_id="r2", tenure_days=5)
        self.simulate(request_id="r3", refund_over={"reason": "buyer_remorse"})

        _, raw, _ = self.call("GET", "/api/metrics")
        metrics = json.loads(raw)
        self.assertEqual(metrics["by_verdict"], {"ALLOW": 1, "ESCALATE": 1, "DENY": 1})
        self.assertEqual(metrics["pending"], 1)
        self.assertEqual(metrics["amount_pending_cents"], 3900)
        self.assertEqual(metrics["amount_blocked_cents"], 3900)
        self.assertAlmostEqual(metrics["auto_approve_rate"], 1 / 3, places=3)


class SlackServerTests(unittest.TestCase):
    def setUp(self):
        self.audit = AuditLog()
        self.ctx = Context(
            policy=POLICY,
            store=MemoryStore(self.audit, SECRET),
            secret=SECRET,
            notifier=LogNotifier(),
            audit=self.audit,
        )
        self.httpd = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            build_handler(self.ctx, scenarios=[], slack_signing_secret=SLACK_SECRET),
        )
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def call(self, method, path, body=None, headers=None, raw_body=None):
        data = raw_body if raw_body is not None else (
            json.dumps(body).encode("utf-8") if body is not None else None
        )
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=data, method=method
        )
        if data is not None:
            request.add_header("Content-Type", "application/json")
        for name, value in (headers or {}).items():
            request.add_header(name, value)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    def pending_approval(self):
        body = {
            "contact_id": "cus-1",
            "customer": customer(tenure_days=5),
            "refund": refund(request_id="r1"),
        }
        status, raw = self.call("POST", "/api/simulate", body)
        self.assertEqual(status, 200, raw)
        _, raw = self.call("GET", "/api/pending")
        return json.loads(raw)["approvals"][0]

    def slack_body(self, approval, action_id="refundguard_approve"):
        return json.dumps(
            {
                "actions": [
                    {
                        "action_id": action_id,
                        "value": f"{approval['approval_id']}|{approval['token']}",
                    }
                ],
                "user": {"username": "sam"},
            }
        )

    def test_slack_action_resolves_with_valid_signature(self):
        approval = self.pending_approval()
        body = self.slack_body(approval)
        timestamp = str(int(time.time()))
        headers = {
            "X-Slack-Request-Timestamp": timestamp,
            "X-Slack-Signature": slack_signature(SLACK_SECRET, timestamp, body),
        }
        status, raw = self.call("POST", "/slack/actions", raw_body=body.encode(), headers=headers)
        self.assertEqual(status, 200, raw)
        self.assertEqual(json.loads(raw)["response_type"], "in_channel")
        resolved = [r for r in self.audit.records() if r["type"] == "approval_resolved"]
        self.assertEqual(resolved[-1]["payload"]["actor"], "sam")

    def test_slack_action_rejects_bad_signature(self):
        approval = self.pending_approval()
        body = self.slack_body(approval)
        headers = {
            "X-Slack-Request-Timestamp": str(int(time.time())),
            "X-Slack-Signature": "v0=deadbeef",
        }
        status, raw = self.call("POST", "/slack/actions", raw_body=body.encode(), headers=headers)
        self.assertEqual(status, 401)
        self.assertIn(b"invalid slack signature", raw)
        self.assertEqual(len([r for r in self.audit.records() if r["type"] == "approval_resolved"]), 0)


if __name__ == "__main__":
    unittest.main()
