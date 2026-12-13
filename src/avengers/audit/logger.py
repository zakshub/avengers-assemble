"""Append-only SHA-256 hash-chained audit logger with automatic secret redaction."""

from __future__ import annotations

import json
import re
from typing import Any

from avengers.models import (
    ActorType,
    AuditVisibility,
    ChainVerificationResult,
    canonical_json,
    new_id,
    sha256_canonical,
    utc_now_iso,
)
from avengers.storage.database import Database

GENESIS_HASH = "0" * 64

_SECRET_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ghp_[A-Za-z0-9]{10,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{10,}"),
    re.compile(r"sk-[A-Za-z0-9\-_]{10,}"),
    re.compile(r"AIza[A-Za-z0-9\-_]{10,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9\-_.=:+/]{8,}", re.IGNORECASE),
    re.compile(r"-----BEGIN [A-Z ]+PRIVATE KEY-----[\s\S]*?-----END [A-Z ]+PRIVATE KEY-----"),
)

_SENSITIVE_KEY_TOKENS: tuple[str, ...] = (
    "secret",
    "token",
    "api_key",
    "apikey",
    "password",
    "passwd",
    "authorization",
    "private_key",
    "credential",
)


def _redact_string(value: str) -> str:
    redacted = value
    for pattern in _SECRET_VALUE_PATTERNS:
        redacted = pattern.sub("[REDACTED]", redacted)
    return redacted


def redact_secrets(obj: Any) -> Any:
    """Recursively scrub secret patterns and sensitive keys before logging or persistence."""
    if isinstance(obj, str):
        return _redact_string(obj)
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            key_lower = str(k).lower()
            if any(tok in key_lower for tok in _SENSITIVE_KEY_TOKENS):
                cleaned[str(k)] = "[REDACTED]"
            else:
                cleaned[str(k)] = redact_secrets(v)
        return cleaned
    if isinstance(obj, list):
        return [redact_secrets(item) for item in obj]
    if isinstance(obj, tuple):
        return [redact_secrets(item) for item in obj]
    return obj


class AuditLogger:
    """Append-only, hash-chained audit trail backed by SQLite triggers."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def record(
        self,
        *,
        event_type: str,
        actor_type: ActorType | str,
        actor_id: str,
        workspace_id: str | None = None,
        task_id: str | None = None,
        approval_id: str | None = None,
        visibility: AuditVisibility = AuditVisibility.INTERNAL,
        payload: dict[str, Any] | None = None,
    ) -> str:
        """Append one redacted, hash-chained audit event atomically."""
        event_id = new_id("evt")
        ts = utc_now_iso()
        actor_type_str = str(actor_type)
        vis_str = str(visibility)
        clean_payload = redact_secrets(payload or {})
        payload_json = canonical_json(clean_payload)

        with self.db.transaction() as conn:
            last = conn.execute(
                "SELECT event_hash FROM audit_events ORDER BY seq DESC LIMIT 1;"
            ).fetchone()
            prev_hash = str(last["event_hash"]) if last is not None else GENESIS_HASH
            digest_input = {
                "prev_hash": prev_hash,
                "event_id": event_id,
                "timestamp_utc": ts,
                "workspace_id": workspace_id,
                "actor_type": actor_type_str,
                "actor_id": actor_id,
                "task_id": task_id,
                "approval_id": approval_id,
                "event_type": event_type,
                "visibility": vis_str,
                "payload_json": payload_json,
            }
            event_hash = sha256_canonical(digest_input)
            conn.execute(
                """
                INSERT INTO audit_events (
                    event_id, timestamp_utc, workspace_id, actor_type, actor_id,
                    task_id, approval_id, event_type, visibility, payload_json,
                    prev_hash, event_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    event_id,
                    ts,
                    workspace_id,
                    actor_type_str,
                    actor_id,
                    task_id,
                    approval_id,
                    event_type,
                    vis_str,
                    payload_json,
                    prev_hash,
                    event_hash,
                ),
            )
        return event_id

    def verify_chain(self) -> ChainVerificationResult:
        """Recompute and verify every link in the audit hash chain."""
        rows = self.db.connection.execute(
            "SELECT * FROM audit_events ORDER BY seq ASC;"
        ).fetchall()
        expected_prev = GENESIS_HASH
        for row in rows:
            seq = int(row["seq"])
            if str(row["prev_hash"]) != expected_prev:
                return ChainVerificationResult(
                    valid=False,
                    event_count=len(rows),
                    broken_seq=seq,
                    reason=f"prev_hash mismatch at seq={seq}",
                )
            digest_input = {
                "prev_hash": str(row["prev_hash"]),
                "event_id": str(row["event_id"]),
                "timestamp_utc": str(row["timestamp_utc"]),
                "workspace_id": row["workspace_id"],
                "actor_type": str(row["actor_type"]),
                "actor_id": str(row["actor_id"]),
                "task_id": row["task_id"],
                "approval_id": row["approval_id"],
                "event_type": str(row["event_type"]),
                "visibility": str(row["visibility"]),
                "payload_json": str(row["payload_json"]),
            }
            expected_hash = sha256_canonical(digest_input)
            if str(row["event_hash"]) != expected_hash:
                return ChainVerificationResult(
                    valid=False,
                    event_count=len(rows),
                    broken_seq=seq,
                    reason=f"event_hash mismatch at seq={seq}",
                )
            expected_prev = expected_hash
        return ChainVerificationResult(
            valid=True,
            event_count=len(rows),
            broken_seq=None,
            reason="ok",
        )

    def list_events(
        self,
        *,
        workspace_id: str | None = None,
        task_id: str | None = None,
        visibility: AuditVisibility | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if workspace_id is not None:
            clauses.append("workspace_id = ?")
            params.append(workspace_id)
        if task_id is not None:
            clauses.append("task_id = ?")
            params.append(task_id)
        if visibility is not None:
            clauses.append("visibility = ?")
            params.append(str(visibility))
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        rows = self.db.connection.execute(
            f"SELECT * FROM audit_events {where_sql} ORDER BY seq ASC LIMIT ?;",
            params,
        ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def reconstruct_task_timeline(self, workspace_id: str, task_id: str) -> dict[str, Any]:
        """Reconstruct a complete task history solely from immutable audit_events."""
        events = self.list_events(workspace_id=workspace_id, task_id=task_id, limit=1000)
        chain = self.verify_chain()
        return {
            "workspace_id": workspace_id,
            "task_id": task_id,
            "chain_valid": chain.valid,
            "event_count": len(events),
            "event_types": [e["event_type"] for e in events],
            "events": events,
        }

    @staticmethod
    def _row_to_dict(row: Any) -> dict[str, Any]:
        return {
            "seq": int(row["seq"]),
            "event_id": str(row["event_id"]),
            "timestamp_utc": str(row["timestamp_utc"]),
            "workspace_id": row["workspace_id"],
            "actor_type": str(row["actor_type"]),
            "actor_id": str(row["actor_id"]),
            "task_id": row["task_id"],
            "approval_id": row["approval_id"],
            "event_type": str(row["event_type"]),
            "visibility": str(row["visibility"]),
            "payload": json.loads(str(row["payload_json"])),
            "prev_hash": str(row["prev_hash"]),
            "event_hash": str(row["event_hash"]),
        }
