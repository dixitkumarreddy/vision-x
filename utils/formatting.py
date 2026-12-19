"""Display formatting and badge helpers for CarePriority."""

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
    PRIORITY_EMERGENCY: {"bg": "#DC2626", "fg": "#FFFFFF", "border": "#B91C1C", "short": "EMERGENCY"},
    PRIORITY_IMMEDIATE: {"bg": "#FEF2F2", "fg": "#991B1B", "border": "#FCA5A5", "short": "IMMEDIATE"},
    PRIORITY_URGENT: {"bg": "#FFF7ED", "fg": "#9A3412", "border": "#FDBA74", "short": "URGENT"},
    PRIORITY_AWAITING_INFO: {"bg": "#FFF1F2", "fg": "#9F1239", "border": "#FDA4AF", "short": "REVIEW REQUIRED"},
    PRIORITY_STANDARD: {"bg": "#EFF6FF", "fg": "#1E40AF", "border": "#BFDBFE", "short": "STANDARD"},
    PRIORITY_REVIEWED: {"bg": "#ECFDF5", "fg": "#065F46", "border": "#A7F3D0", "short": "REVIEWED"},
}

WORKFLOW_STYLE = {
    "EMERGENCY": {"bg": "#DC2626", "fg": "#FFFFFF", "border": "#B91C1C"},
    "UNDER REVIEW": {"bg": "#EEF2FF", "fg": "#3730A3", "border": "#C7D2FE"},
    "PAUSED": {"bg": "#FFFBEB", "fg": "#92400E", "border": "#FDE68A"},
    "REVIEW REQUIRED": {"bg": "#FFF1F2", "fg": "#9F1239", "border": "#FECDD3"},
    "WAITING": {"bg": "#F1F5F9", "fg": "#334155", "border": "#CBD5E1"},
    "REVIEW COMPLETED": {"bg": "#ECFDF5", "fg": "#065F46", "border": "#A7F3D0"},
    "AVAILABLE": {"bg": "#ECFDF5", "fg": "#065F46", "border": "#A7F3D0"},
    "BUSY": {"bg": "#FFF7ED", "fg": "#9A3412", "border": "#FED7AA"},
}


def status_pill_html(label: str | None) -> str:
    text = (label or "WAITING").strip()
    style = WORKFLOW_STYLE.get(text, {"bg": "#F1F5F9", "fg": "#334155", "border": "#CBD5E1"})
    return (
        f"<span style=\"display:inline-block;padding:3px 10px;border-radius:999px;"
        f"font-size:0.74rem;font-weight:700;letter-spacing:0.03em;"
        f"background:{style['bg']};color:{style['fg']};border:1px solid {style['border']};"
        f"white-space:nowrap;\">{text}</span>"
    )


def ai_pill_html(text: str = "AI Advisory") -> str:
    return (
        "<span style=\"display:inline-block;padding:2px 8px;border-radius:999px;"
        "font-size:0.71rem;font-weight:600;background:#EEF2F6;color:#334155;"
        "border:1px solid #CBD5E1;white-space:nowrap;\">"
        f"{text}</span>"
    )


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
