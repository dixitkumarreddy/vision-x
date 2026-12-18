"""Audit logging service backed by SQLite."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from database import get_connection
from utils.formatting import now_iso


def log_event(
    event_type: str,
    actor: str = "Staff User",
    patient_id: str | None = None,
    previous_value: str | None = None,
    new_value: str | None = None,
    reason: str | None = None,
    timestamp: str | None = None,
    db_path: Path | str | None = None,
) -> int:
    """Persist an immutable audit log record and return its event_id."""
    ts = timestamp or now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO audit_logs (
                patient_id, event_type, previous_value, new_value,
                reason, actor, timestamp
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                patient_id,
                event_type,
                previous_value,
                new_value,
                reason,
                actor or "Staff User",
                ts,
            ),
        )
        return int(cursor.lastrowid)


def get_audit_logs(
    patient_id: str | None = None,
    event_type: str | None = None,
    date_filter: str | None = None,
    limit: int = 300,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Query audit logs with optional patient_id, event_type, and YYYY-MM-DD date filters."""
    clauses: list[str] = []
    params: list[Any] = []

    if patient_id and patient_id.strip():
        clauses.append("UPPER(patient_id) LIKE ?")
        params.append(f"%{patient_id.strip().upper()}%")

    if event_type and event_type != "All":
        clauses.append("event_type = ?")
        params.append(event_type)

    if date_filter and date_filter.strip():
        clauses.append("timestamp LIKE ?")
        params.append(f"{date_filter.strip()}%")

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)

    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT event_id, patient_id, event_type, previous_value,
                   new_value, reason, actor, timestamp
            FROM audit_logs
            {where_sql}
            ORDER BY event_id DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
    return [dict(r) for r in rows]


def get_recent_overrides(limit: int = 5, db_path: Path | str | None = None) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT event_id, patient_id, event_type, previous_value,
                   new_value, reason, actor, timestamp
            FROM audit_logs
            WHERE event_type = 'STAFF_OVERRIDE'
            ORDER BY event_id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]
