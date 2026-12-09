"""Local demo server.

This exists so you can show the thing to a human without an AWS account. It speaks
the same shapes the production path uses (interception in, signed approval out,
audit export), so a demo that lands here is a demo that ports.
"""

from __future__ import annotations

import json
import logging
import secrets
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import tokens
from .intercept import Context, process
from .policy import ALLOW, DENY, ESCALATE, PolicyError
from .store import AlreadyResolved, Unauthorized

VERDICTS = (ALLOW, ESCALATE, DENY)

DASHBOARD = Path(__file__).with_name("dashboard.html")

#: Anything larger than this is not a refund event; refuse before allocating it.
MAX_BODY_BYTES = 1 << 20  # 1 MiB

log = logging.getLogger(__name__)

#: Sent on every response. The demo has no auth boundary of its own, so these
#: headers are the control that keeps a browser tab from being the attack surface.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}

CSP_NONCE_TEMPLATE = (
    "default-src 'none'; "
    "script-src 'nonce-{nonce}'; "
    "style-src 'unsafe-inline'; "
    "connect-src 'self'; "
    "img-src 'self' data:; "
    "base-uri 'none'; "
    "form-action 'none'; "
    "frame-ancestors 'none'"
)
CSP_DEFAULT = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"


class PayloadTooLarge(ValueError):
    """Request body exceeded MAX_BODY_BYTES."""


class QuietHTTPServer(ThreadingHTTPServer):
    """Demo server that does not dump tracebacks when a browser tab disconnects."""

    daemon_threads = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        return


def _json_bytes(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")


def build_handler(
    ctx: Context,
    scenarios: list[dict[str, Any]] | None = None,
    slack_signing_secret: str | None = None,
    demo_actor: str = "local-demo",
):
    dashboard_html = DASHBOARD.read_text(encoding="utf-8")
    scenarios = scenarios or []

    class Handler(BaseHTTPRequestHandler):
        server_version = "RefundGuard"
        sys_version = ""
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:  # quiet demo
            return

        # -- helpers -------------------------------------------------------
        def _send(
            self,
            code: int,
            body: bytes,
            content_type: str,
            extra: dict[str, str] | None = None,
        ) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for name, value in SECURITY_HEADERS.items():
                self.send_header(name, value)
            if extra:
                for name, value in extra.items():
                    self.send_header(name, value)
            if code == 413:
                # We did not drain the body; do not reuse the connection.
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):  # client hung up
                self.close_connection = True

        def _json(
            self, code: int, payload: Any, extra: dict[str, str] | None = None
        ) -> None:
            headers = {"Content-Security-Policy": CSP_DEFAULT}
            if extra:
                headers.update(extra)
            self._send(
                code, _json_bytes(payload), "application/json; charset=utf-8", headers
            )

        def _read_body(self) -> bytes:
            raw_length = self.headers.get("Content-Length")
            try:
                length = int(raw_length or 0)
            except (TypeError, ValueError) as exc:
                raise ValueError("invalid Content-Length header") from exc
            if length < 0:
                raise ValueError("invalid Content-Length header")
            if length > MAX_BODY_BYTES:
                raise PayloadTooLarge(
                    f"request body exceeds {MAX_BODY_BYTES} bytes"
                )
            return self.rfile.read(length) if length else b""

        def _read_json(self) -> dict[str, Any]:
            raw = self._read_body()
            if not raw:
                return {}
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("request body must be valid UTF-8 JSON") from exc
            if not isinstance(payload, dict):
                raise ValueError("request body must be a JSON object")
            return payload

        def _query(self) -> dict[str, list[str]]:
            return parse_qs(urlparse(self.path).query)

        def _int_param(self, query: dict[str, list[str]], name: str) -> int | None:
            raw = query.get(name, [None])[0]
            if raw is None or raw == "":
                return None
            try:
                value = int(raw)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{name} must be an integer") from exc
            if value < 0:
                raise ValueError(f"{name} must be non-negative")
            return value

        def _error(self, code: int, message: str) -> None:
            self._json(code, {"error": message})

        # -- routing -------------------------------------------------------
        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            try:
                if path in ("/", "/index.html"):
                    nonce = secrets.token_urlsafe(16)
                    body = dashboard_html.replace("__CSP_NONCE__", nonce).encode("utf-8")
                    self._send(
                        200,
                        body,
                        "text/html; charset=utf-8",
                        {"Content-Security-Policy": CSP_NONCE_TEMPLATE.format(nonce=nonce)},
                    )
                elif path == "/health":
                    self._json(200, {"ok": True, "ts": int(time.time())})
                elif path == "/api/pending":
                    self._json(200, {"approvals": [a.to_dict() for a in ctx.store.list_pending()]})
                elif path == "/api/decisions":
                    query = self._query()
                    decision = (query.get("decision", [""])[0] or "").upper() or None
                    if decision is not None and decision not in VERDICTS:
                        self._error(400, f"decision must be one of {', '.join(VERDICTS)}")
                        return
                    limit = self._int_param(query, "limit")
                    if limit is None:
                        limit = 50
                    elif limit < 1:
                        raise ValueError("limit must be at least 1")
                    limit = min(limit, 200)
                    records, total, next_before = ctx.store.list_decisions(
                        decision=decision,
                        limit=limit,
                        before=self._int_param(query, "before"),
                        after=self._int_param(query, "after"),
                    )
                    self._json(
                        200,
                        {"decisions": records, "total": total, "next_before": next_before},
                    )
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
                        {
                            "Content-Disposition": 'attachment; filename="refundguard-audit.jsonl"',
                            "Content-Security-Policy": CSP_DEFAULT,
                        },
                    )
                else:
                    self._error(404, "no such route")
            except ValueError as exc:
                self._error(400, f"bad request: {exc}")
            except Exception:
                log.exception("unhandled error on GET %s", path)
                self._error(500, "internal server error")

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            try:
                if path == "/api/simulate":
                    payload = self._read_json()
                    customer = payload.get("customer") or {}
                    refund = payload.get("refund") or {}
                    if not isinstance(customer, dict) or not isinstance(refund, dict):
                        raise ValueError("customer and refund must be objects")
                    event = {
                        "contact_id": payload.get("contact_id") or f"web-{uuid.uuid4().hex[:8]}",
                        "customer": customer,
                        "refund": dict(refund),
                    }
                    if payload.get("fresh") or "request_id" not in event["refund"]:
                        event["refund"]["request_id"] = f"req-{uuid.uuid4().hex[:10]}"
                    self._json(200, process(event, ctx))

                elif path.startswith("/api/approvals/") and path.endswith("/resolve"):
                    approval_id = path[len("/api/approvals/") : -len("/resolve")]
                    if not approval_id or "/" in approval_id:
                        raise ValueError("invalid approval id")
                    payload = self._read_json()
                    # Identity is assigned by the server, not asserted by the caller:
                    # the demo has no auth, and the audit trail must not record a
                    # name the client picked for itself.
                    approval = ctx.store.resolve(
                        approval_id,
                        str(payload.get("decision", "")),
                        demo_actor,
                        str(payload.get("token", "")),
                    )
                    self._json(200, {"approval": approval.to_dict()})

                elif path == "/slack/actions":
                    self._handle_slack()
                else:
                    self._error(404, "no such route")
            except PayloadTooLarge as exc:
                self._error(413, str(exc))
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
            except Exception:
                log.exception("unhandled error on POST %s", path)
                self._error(500, "internal server error")

        # -- slack ---------------------------------------------------------
        def _handle_slack(self) -> None:
            # Fail closed: a Slack route without signature verification is an
            # unauthenticated approval endpoint. Refuse to expose one.
            if not slack_signing_secret:
                self._error(503, "slack integration is not configured")
                return

            raw = self._read_body().decode("utf-8", errors="replace")
            content_type = self.headers.get("Content-Type", "")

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
                form = parse_qs(raw)
                if "payload" not in form:
                    raise ValueError("slack payload missing")
                payload = json.loads(form["payload"][0])
            else:
                payload = json.loads(raw or "{}")
            if not isinstance(payload, dict):
                raise ValueError("slack payload must be an object")

            from .slack import parse_action

            approval_id, decision, token, actor = parse_action(payload)
            approval = ctx.store.resolve(approval_id, decision, actor, token)
            # Slack expects a 200 quickly; the card update is out of scope here.
            self._json(200, {"response_type": "in_channel", "text": f"{approval.status} by {actor}"})

    return Handler


def serve(ctx: Context, port: int = 8765, scenarios=None, slack_signing_secret=None) -> None:
    handler = build_handler(ctx, scenarios=scenarios, slack_signing_secret=slack_signing_secret)
    httpd = QuietHTTPServer(("127.0.0.1", port), handler)
    print(f"RefundGuard demo running at http://127.0.0.1:{port}")
    print("  POST /api/simulate   GET /api/pending   GET /audit/export")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping")
    finally:
        httpd.server_close()
