"""Approval tokens and the approval lifecycle.

An approval action must be:
  * unforgeable  -> HMAC over (approval_id, expiry) with a server-side secret
  * scoped       -> the token names one approval, not "any request with this id"
  * expiring     -> short window, because a stale refund approval is a liability
  * single-use   -> resolving twice is an error, not a no-op
"""

from __future__ import annotations

import hashlib
import hmac
import time
from typing import Any


def sign_token(secret: str, subject: str, expires_at: int | None = None, ttl: int = 86_400) -> str:
    """Sign a capability for `subject` (an approval id) until `expires_at`."""
    expiry = int(expires_at if expires_at is not None else time.time() + ttl)
    message = f"{subject}:{expiry}".encode("utf-8")
    signature = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return f"{expiry}.{signature}"


def verify_token(secret: str, subject: str, token: str, now: int | None = None) -> bool:
    try:
        expiry_part, signature = token.split(".", 1)
        expiry = int(expiry_part)
    except (AttributeError, ValueError):
        return False

    current = int(now if now is not None else time.time())
    if expiry < current:
        return False

    message = f"{subject}:{expiry}".encode("utf-8")
    expected = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature, expected)


def verify_slack_signature(
    signing_secret: str,
    timestamp: str,
    body: str,
    signature: str,
    tolerance: int = 300,
    now: int | None = None,
) -> bool:
    """Verify Slack's `X-Slack-Signature` / `X-Slack-Request-Timestamp` headers."""
    try:
        ts = int(timestamp)
        if abs(int(now if now is not None else time.time()) - ts) > tolerance:
            return False
        base = f"v0:{timestamp}:{body}".encode("utf-8")
        expected = "v0=" + hmac.new(
            signing_secret.encode("utf-8"), base, hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, signature)
    except (TypeError, ValueError):
        return False


def authorizes(secret: str, subject: str, token: str, now: int | None = None) -> bool:
    return verify_token(secret, subject, token, now=now)
