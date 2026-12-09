"""Append-only, hash-chained audit log.

This module is the actual product. A logfile is a logfile. A hash chain is
*evidence*: every record commits to the one before it, so editing any past record
breaks verification from that point forward and you can prove it.

Record shape::

    {
      "seq": 42,
      "ts": "2026-12-09T18:22:31.004Z",
      "prev_hash": "<hex>",
      "type": "decision" | "approval_requested" | "approval_resolved",
      "payload": {...},
      "hash": "sha256(canonical(seq, ts, prev_hash, type, payload))"
    }
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable

GENESIS = "0" * 64
ANCHOR_SUFFIX = ".head"


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def canonical(obj: Any) -> str:
    """Stable byte-for-byte serialization used for hashing."""
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def record_hash(seq: int, ts: str, prev_hash: str, type_: str, payload: Any) -> str:
    return sha256_hex(
        canonical(
            {
                "seq": seq,
                "ts": ts,
                "prev_hash": prev_hash,
                "type": type_,
                "payload": payload,
            }
        )
    )


class AuditLog:
    """Hash-chained append-only log, optionally persisted as JSON Lines.

    A hash chain proves that *if* you hold a head hash, no earlier record changed.
    It does not, by itself, notice that the last N records were deleted. When a
    `secret` is supplied, a signed head (`<path>.head`) is maintained alongside
    the log so truncation and wholesale rewrites are detected too. The anchor
    lives on the same disk, so it is tamper-*evident*, not tamper-*proof*: ship
    the head somewhere the writer cannot rewrite it (S3 Object Lock, a second
    account) for a real evidence trail.
    """

    def __init__(
        self,
        path: str | None = None,
        clock: Callable[[], str] = _utcnow,
        secret: str | None = None,
    ):
        self.path = path
        self._clock = clock
        self.secret = secret
        self._lock = threading.RLock()
        self._seq = 0
        self._prev = GENESIS
        self._records: list[dict[str, Any]] = []
        self._anchor_problem: str | None = None
        if path and os.path.exists(path) and os.path.getsize(path) > 0:
            self._load()
        if self._anchor_path:
            self._check_anchor()

    # -- internals ---------------------------------------------------------
    def _load(self) -> None:
        with open(self.path, "r", encoding="utf-8") as fh:
            for line_no, line in enumerate(fh, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"audit log corrupted at line {line_no}: {exc}"
                    ) from exc
                self._seq = int(record["seq"])
                self._prev = str(record["hash"])
                self._records.append(record)

    def _write_line(self, record: dict[str, Any]) -> None:
        if not self.path:
            return
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(canonical(record))
            fh.write("\n")

    def _truncate_to(self, size: int) -> None:
        """Undo a partially written append. Raises if the file cannot be repaired."""
        if not self.path:
            return
        with open(self.path, "r+b") as fh:
            fh.truncate(size)

    # -- signed head -------------------------------------------------------
    @property
    def _anchor_path(self) -> str | None:
        if self.path and self.secret:
            return self.path + ANCHOR_SUFFIX
        return None

    def _head_mac(self, seq: int, digest: str) -> str:
        message = f"{seq}:{digest}".encode("utf-8")
        return hmac.new(
            str(self.secret).encode("utf-8"), message, hashlib.sha256
        ).hexdigest()

    def _write_anchor(self, seq: int, digest: str) -> None:
        path = self._anchor_path
        if not path:
            return
        payload = {"seq": seq, "hash": digest, "mac": self._head_mac(seq, digest)}
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, sort_keys=True)
        # Windows refuses os.replace while another process holds the target open.
        # A concurrent `verify` (the dashboard polls /api/audit/verify) can do
        # exactly that, and the failure is a transient sharing violation, not a
        # corrupt head. Retry briefly before giving up.
        for attempt in range(50):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 49:
                    raise
                time.sleep(0.01)

    def _read_anchor(self) -> tuple[int, str]:
        """Return (seq, hash) or raise ValueError if unreadable/forged."""
        path = self._anchor_path
        if not path or not os.path.exists(path):
            raise ValueError("signed head is missing")
        try:
            with open(path, "r", encoding="utf-8") as fh:
                anchor = json.load(fh)
            seq = int(anchor["seq"])
            digest = str(anchor["hash"])
            mac = str(anchor["mac"])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ValueError("signed head is unreadable") from exc
        if not hmac.compare_digest(mac, self._head_mac(seq, digest)):
            raise ValueError("signed head MAC does not match")
        return seq, digest

    def _check_anchor(self) -> None:
        if not self._anchor_path or not os.path.exists(self._anchor_path):
            return  # nothing to compare against; verify() will say so
        try:
            seq, digest = self._read_anchor()
        except ValueError as exc:
            self._anchor_problem = str(exc)
            return
        if seq != self._seq or digest != self._prev:
            self._anchor_problem = (
                "audit log does not match its signed head "
                f"(file seq {self._seq}, signed head seq {seq})"
            )

    # -- public API --------------------------------------------------------
    def append(self, type_: str, payload: Any) -> dict[str, Any]:
        with self._lock:
            if self._anchor_problem:
                raise RuntimeError(
                    "refusing to append to a log that does not match its signed head: "
                    + self._anchor_problem
                )
            seq = self._seq + 1
            ts = self._clock()
            prev = self._prev
            digest = record_hash(seq, ts, prev, type_, payload)
            record = {
                "seq": seq,
                "ts": ts,
                "prev_hash": prev,
                "type": type_,
                "payload": payload,
                "hash": digest,
            }
            size_before = (
                os.path.getsize(self.path)
                if self.path and os.path.exists(self.path)
                else 0
            )
            try:
                self._write_line(record)
                if self._anchor_path:
                    self._write_anchor(seq, digest)
            except OSError:
                # A record without its matching head looks like truncation forever:
                # every later append would refuse. Undo the line before surfacing.
                try:
                    self._truncate_to(size_before)
                except OSError as rollback_exc:
                    self._anchor_problem = (
                        f"failed to roll back a partial append: {rollback_exc}"
                    )
                raise
            self._seq = seq
            self._prev = digest
            self._records.append(record)
            return record

    def records(self) -> list[dict[str, Any]]:
        if not self.path:
            return list(self._records)
        if not os.path.exists(self.path):
            return []
        out: list[dict[str, Any]] = []
        with open(self.path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
        return out

    def verify(self, records: list[dict[str, Any]] | None = None) -> tuple[bool, str]:
        """Verify the chain. Returns (ok, human-readable detail).

        Serialized against `append`: on Windows a reader holding the head open
        makes the atomic replace fail, and a reader can also see a half-written
        log line. The lock removes both races inside one process.
        """
        with self._lock:
            return self._verify(records)

    def _verify(self, records: list[dict[str, Any]] | None = None) -> tuple[bool, str]:
        items = records if records is not None else self.records()
        prev = GENESIS
        expected_seq = 1
        for record in items:
            seq = int(record.get("seq", -1))
            if seq != expected_seq:
                return False, (
                    f"sequence gap at record {seq}: expected {expected_seq} "
                    "(records were removed or reordered)"
                )
            if record.get("prev_hash") != prev:
                return False, f"broken link at seq {seq}: prev_hash does not match"
            recomputed = record_hash(
                seq,
                str(record.get("ts")),
                str(record.get("prev_hash")),
                str(record.get("type")),
                record.get("payload"),
            )
            if recomputed != record.get("hash"):
                return False, (
                    f"tampered record at seq {seq}: hash mismatch "
                    f"(stored {str(record.get('hash'))[:12]}…, "
                    f"recomputed {recomputed[:12]}…)"
                )
            prev = str(record["hash"])
            expected_seq += 1

        if self._anchor_problem:
            return False, f"chain intact but {self._anchor_problem}"

        if self._anchor_path:
            if not os.path.exists(self._anchor_path):
                return True, (
                    f"ok: {len(items)} records, chain intact "
                    "(no signed head yet; unanchored history)"
                )
            try:
                anchor_seq, anchor_hash = self._read_anchor()
            except ValueError as exc:
                return False, str(exc)
            head_hash = str(items[-1]["hash"]) if items else GENESIS
            if anchor_seq != len(items) or anchor_hash != head_hash:
                return False, (
                    "signed head mismatch: file has "
                    f"{len(items)} records ending {head_hash[:12]}…, "
                    f"head says {anchor_seq} ending {anchor_hash[:12]}… "
                    "(tail truncated or replaced)"
                )

        return True, f"ok: {len(items)} records, chain intact"

    def export_jsonl(self) -> str:
        return "\n".join(canonical(r) for r in self.records()) + "\n"
