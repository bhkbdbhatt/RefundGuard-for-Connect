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
import json
import os
import threading
from datetime import datetime, timezone
from typing import Any, Callable

GENESIS = "0" * 64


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
    """Hash-chained append-only log, optionally persisted as JSON Lines."""

    def __init__(self, path: str | None = None, clock: Callable[[], str] = _utcnow):
        self.path = path
        self._clock = clock
        self._lock = threading.RLock()
        self._seq = 0
        self._prev = GENESIS
        self._records: list[dict[str, Any]] = []
        if path and os.path.exists(path) and os.path.getsize(path) > 0:
            self._load()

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

    # -- public API --------------------------------------------------------
    def append(self, type_: str, payload: Any) -> dict[str, Any]:
        with self._lock:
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
            self._write_line(record)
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
        """Verify the chain. Returns (ok, human-readable detail)."""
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
        return True, f"ok: {len(items)} records, chain intact"

    def export_jsonl(self) -> str:
        return "\n".join(canonical(r) for r in self.records()) + "\n"
