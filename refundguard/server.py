"""Local demo server.

This exists so you can show the thing to a human without an AWS account. It speaks
the same shapes the production path uses (interception in, signed approval out,
audit export), so a demo that lands here is a demo that ports.
"""

from __future__ import annotations

import json
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import tokens
from .intercept import Context, process
from .policy import PolicyError
from .store import AlreadyResolved, Unauthorized

DASHBOARD = Path(__file__).with_name("dashboard.html")


def _json_bytes(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")


def build_handler(
    ctx: Context,
    scenarios: list[dict[str, Any]] | None = None,
    slack_signing_secret: str | None = None,
):
    dashboard_html = DASHBOARD.read_text(encoding="utf-8")
    scenarios = scenarios or []

    class Handler(BaseHTTPRequestHandler):
        server_version = "RefundGuard/0.1"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:  # quiet demo
            return

        # -- helpers -------------------------------------------------------
        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, payload: Any) -> None:
            self._send(code, _json_bytes(payload), "application/json; charset=utf-8")

        def _read_body(self) -> bytes:
            length = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(length) if length else b""

        def _read_json(self) -> dict[str, Any]:
            raw = self._read_body()
            if not raw:
                return {}
            return json.loads(raw.decode("utf-8"))

        def _error(self, code: int, message: str) -> None:
            self._json(code, {"error": message})

        # -- routing -------------------------------------------------------
        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            try:
                if path in ("/", "/index.html"):
                    self._send(200, dashboard_html.encode("utf-8"), "text/html; charset=utf-8")
                elif path == "/health":
                    self._json(200, {"ok": True, "ts": int(time.time())})
                elif path == "/api/pending":
                    self._json(200, {"approvals": [a.to_dict() for a in ctx.store.list_pending()]})
                elif path == "/api/policy":
                    self._json(200, ctx.policy)
                elif path == "/api/metrics":
                    self._json(200, ctx.store.counts())
                elif path == "/api/scenarios":
                    self._json(200, {"scenarios": scenarios})
                elif path == "/api/audit/verify":
                    ok, detail = ctx.audit.verify()
                    self._json(200, {"ok": ok, "detail": detail, "records": len(ctx.audit.records())})
                elif path == "/audit/export":
                    self._send(
                        200,
                        ctx.audit.export_jsonl().encode("utf-8"),
                        "application/x-ndjson; charset=utf-8",
                    )
                else:
                    self._error(404, f"no route: {path}")
            except Exception as exc:  # pragma: no cover - defensive
                self._error(500, f"{type(exc).__name__}: {exc}")

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            try:
                if path == "/api/simulate":
                    payload = self._read_json()
                    event = {
                        "contact_id": payload.get("contact_id") or f"web-{uuid.uuid4().hex[:8]}",
                        "customer": payload.get("customer", {}),
                        "refund": dict(payload.get("refund", {})),
                    }
                    if payload.get("fresh") or "request_id" not in event["refund"]:
                        event["refund"]["request_id"] = f"req-{uuid.uuid4().hex[:10]}"
                    self._json(200, process(event, ctx))

                elif path.startswith("/api/approvals/") and path.endswith("/resolve"):
                    approval_id = path[len("/api/approvals/") : -len("/resolve")]
                    payload = self._read_json()
                    approval = ctx.store.resolve(
                        approval_id,
                        str(payload.get("decision", "")),
                        str(payload.get("actor") or "dashboard-user"),
                        str(payload.get("token", "")),
                    )
                    self._json(200, {"approval": approval.to_dict()})

                elif path == "/slack/actions":
                    self._handle_slack()
                else:
                    self._error(404, f"no route: {path}")
            except AlreadyResolved as exc:
                self._error(409, str(exc))
            except Unauthorized as exc:
                self._error(403, str(exc))
            except KeyError as exc:
                self._error(404, f"unknown approval: {exc}")
            except PolicyError as exc:
                self._error(400, str(exc))
            except (ValueError, json.JSONDecodeError) as exc:
                self._error(400, f"bad request: {exc}")
            except Exception as exc:  # pragma: no cover - defensive
                self._error(500, f"{type(exc).__name__}: {exc}")

        # -- slack ---------------------------------------------------------
        def _handle_slack(self) -> None:
            raw = self._read_body().decode("utf-8")
            content_type = self.headers.get("Content-Type", "")

            if slack_signing_secret:
                ok = tokens.verify_slack_signature(
                    slack_signing_secret,
                    self.headers.get("X-Slack-Request-Timestamp", "0"),
                    raw,
                    self.headers.get("X-Slack-Signature", ""),
                )
                if not ok:
                    self._error(401, "invalid slack signature")
                    return

            if "application/x-www-form-urlencoded" in content_type:
                payload = json.loads(parse_qs(raw)["payload"][0])
            else:
                payload = json.loads(raw or "{}")

            from .slack import parse_action

            approval_id, decision, token, actor = parse_action(payload)
            approval = ctx.store.resolve(approval_id, decision, actor, token)
            # Slack expects a 200 quickly; the card update is out of scope here.
            self._json(200, {"response_type": "in_channel", "text": f"{approval.status} by {actor}"})

    return Handler


def serve(ctx: Context, port: int = 8765, scenarios=None, slack_signing_secret=None) -> None:
    handler = build_handler(ctx, scenarios=scenarios, slack_signing_secret=slack_signing_secret)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
    print(f"RefundGuard demo running at http://127.0.0.1:{port}")
    print("  POST /api/simulate   GET /api/pending   GET /audit/export")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping")
    finally:
        httpd.server_close()
