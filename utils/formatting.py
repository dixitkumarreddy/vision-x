"""Display formatting and badge helpers for TriageFlow AI."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from config import (
    PRIORITY_AWAITING_INFO,
    PRIORITY_EMERGENCY,
    PRIORITY_IMMEDIATE,
    PRIORITY_REVIEWED,
    PRIORITY_STANDARD,
    PRIORITY_URGENT,
)

PRIORITY_STYLE = {
    PRIORITY_EMERGENCY: {"bg": "#DC2626", "fg": "#FFFFFF", "border": "#991B1B", "short": "EMERGENCY"},
    PRIORITY_IMMEDIATE: {"bg": "#FEE2E2", "fg": "#991B1B", "border": "#EF4444", "short": "IMMEDIATE"},
    PRIORITY_URGENT: {"bg": "#FFEDD5", "fg": "#9A3412", "border": "#F97316", "short": "URGENT"},
    PRIORITY_AWAITING_INFO: {"bg": "#FEF3C7", "fg": "#92400E", "border": "#F59E0B", "short": "AWAITING INFO"},
    PRIORITY_STANDARD: {"bg": "#DBEAFE", "fg": "#1E40AF", "border": "#3B82F6", "short": "STANDARD"},
    PRIORITY_REVIEWED: {"bg": "#DCFCE7", "fg": "#166534", "border": "#22C55E", "short": "REVIEWED"},
}


def now_iso() -> str:
    """Return current local-aware ISO timestamp trimmed to seconds."""
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def format_timestamp(ts: str | None) -> str:
    if not ts:
        return "—"
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return str(ts)


def format_time_only(ts: str | None) -> str:
    if not ts:
        return "—"
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt.strftime("%H:%M")
    except ValueError:
        return str(ts)


def safe_json_loads(raw: str | None, default: Any = None) -> Any:
    if default is None:
        default = []
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def format_vital(value: Any, unit: str = "") -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        return "Not recorded"
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return f"{value} {unit}".strip()


def priority_badge_html(label: str | None) -> str:
    text = label or "Unknown"
    style = PRIORITY_STYLE.get(
        text, {"bg": "#E2E8F0", "fg": "#334155", "border": "#94A3B8", "short": text}
    )
    extra = "letter-spacing:0.04em;font-weight:700;" if text == PRIORITY_EMERGENCY else "font-weight:600;"
    return (
        f"<span style=\"display:inline-block;padding:3px 10px;border-radius:999px;"
        f"font-size:0.78rem;{extra}background:{style['bg']};"
        f"color:{style['fg']};border:1px solid {style['border']};"
        f"white-space:nowrap;\">{text}</span>"
    )


def ai_status_label(status: str | None) -> str:
    mapping = {
        "completed": "AI Completed",
        "failed": "AI Unavailable",
        "pending": "AI Pending",
        "skipped": "Rules Only (Demo)",
    }
    return mapping.get(status or "", status or "Unknown")


def build_vitals_snapshot(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "heart_rate": record.get("heart_rate"),
        "blood_pressure": record.get("blood_pressure"),
        "spo2": record.get("spo2"),
        "respiratory_rate": record.get("respiratory_rate"),
        "temperature": record.get("temperature"),
        "pain_severity": record.get("pain_severity"),
    }
