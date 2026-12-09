import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from refundguard.audit import AuditLog
from refundguard.intercept import Context, LogNotifier
from refundguard.server import build_handler
from refundguard.store import MemoryStore
from tests.support import POLICY, customer, refund

SECRET = "test-secret"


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

    def call(self, method, path, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=data, method=method
        )
        if body is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    def simulate(self, **customer_over):
        body = {
            "contact_id": "cus-1",
            "customer": customer(**customer_over),
            "refund": dict(refund()),
        }
        status, raw = self.call("POST", "/api/simulate", body)
        self.assertEqual(status, 200, raw)
        return json.loads(raw)

    def test_health(self):
        status, raw = self.call("GET", "/health")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(raw)["ok"])

    def test_dashboard_served(self):
        status, raw = self.call("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"RefundGuard", raw)

    def test_simulate_allow(self):
        result = self.simulate()
        self.assertEqual(result["action"], "EXECUTE")

    def test_escalate_then_resolve(self):
        result = self.simulate(tenure_days=5)
        self.assertEqual(result["action"], "PAUSE")
        approval = result["approval"]

        status, raw = self.call("GET", "/api/pending")
        self.assertEqual(status, 200)
        pending = json.loads(raw)["approvals"]
        self.assertEqual(len(pending), 1)

        status, raw = self.call(
            "POST",
            f"/api/approvals/{approval['approval_id']}/resolve",
            {"decision": "APPROVED", "token": pending[0]["token"], "actor": "sup"},
        )
        self.assertEqual(status, 200, raw)

        status, _ = self.call(
            "POST",
            f"/api/approvals/{approval['approval_id']}/resolve",
            {"decision": "APPROVED", "token": pending[0]["token"], "actor": "sup"},
        )
        self.assertEqual(status, 409)

    def test_forged_token_rejected(self):
        result = self.simulate(tenure_days=5)
        status, _ = self.call(
            "POST",
            f"/api/approvals/{result['approval']['approval_id']}/resolve",
            {"decision": "APPROVED", "token": "1.deadbeef", "actor": "attacker"},
        )
        self.assertEqual(status, 403)

    def test_slack_action_resolves(self):
        result = self.simulate(tenure_days=5)
        _, raw = self.call("GET", "/api/pending")
        approval = json.loads(raw)["approvals"][0]
        payload = {
            "actions": [
                {
                    "action_id": "refundguard_approve",
                    "value": f"{approval['approval_id']}|{approval['token']}",
                }
            ],
            "user": {"username": "sam"},
        }
        status, raw = self.call("POST", "/slack/actions", payload)
        self.assertEqual(status, 200, raw)
        self.assertEqual(json.loads(raw)["response_type"], "in_channel")

    def test_audit_export_and_verify(self):
        self.simulate()
        self.simulate(tenure_days=5)
        status, raw = self.call("GET", "/api/audit/verify")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(raw)["ok"])

        status, raw = self.call("GET", "/audit/export")
        self.assertEqual(status, 200)
        records = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line]
        ok, detail = self.audit.verify(records)
        self.assertTrue(ok, detail)


if __name__ == "__main__":
    unittest.main()
