"""Audit history viewer component."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from audit_service import get_audit_logs
from config import (
    EVENT_AI_FAILED,
    EVENT_AI_SUCCESS,
    EVENT_ASSESSMENT_PAUSED,
    EVENT_ASSESSMENT_RESUMED,
    EVENT_DEMO_CLEARED,
    EVENT_DEMO_LOADED,
    EVENT_DEMO_RESET,
    EVENT_DOCTOR_ASSIGNED,
    EVENT_DOCTOR_RELEASED,
    EVENT_EMERGENCY_REALLOCATION,
    EVENT_EMERGENCY_REGISTERED,
    EVENT_MARKED_REVIEWED,
    EVENT_PATIENT_DELETED,
    EVENT_REASSESSED,
    EVENT_REGISTERED,
    EVENT_REVIEW_COMPLETED,
    EVENT_SETTINGS_UPDATED,
    EVENT_STAFF_OVERRIDE,
    EVENT_STATUS_CHANGED,
    EVENT_UPDATED,
)
from utils.formatting import format_timestamp

ALL_EVENTS = [
    "All",
    EVENT_EMERGENCY_REGISTERED,
    EVENT_REGISTERED,
    EVENT_UPDATED,
    EVENT_AI_SUCCESS,
    EVENT_AI_FAILED,
    EVENT_REASSESSED,
    EVENT_STATUS_CHANGED,
    EVENT_DOCTOR_ASSIGNED,
    EVENT_DOCTOR_RELEASED,
    EVENT_ASSESSMENT_PAUSED,
    EVENT_ASSESSMENT_RESUMED,
    EVENT_EMERGENCY_REALLOCATION,
    EVENT_REVIEW_COMPLETED,
    EVENT_STAFF_OVERRIDE,
    EVENT_MARKED_REVIEWED,
    EVENT_PATIENT_DELETED,
    EVENT_DEMO_LOADED,
    EVENT_DEMO_CLEARED,
    EVENT_DEMO_RESET,
    EVENT_SETTINGS_UPDATED,
]


def render_audit_history() -> None:
    st.markdown("## Audit History")
    st.caption(
        "SQLite-persisted log of patient registrations, AI assessments and failures, "
        "reassessments, priority changes, staff overrides, reviews, and demo resets."
    )

    default_pid = st.session_state.pop("audit_patient_filter", "")

    with st.container(border=True):
        f1, f2, f3 = st.columns([1.4, 1.6, 1.3])
        with f1:
            patient_filter = st.text_input("Filter by Patient ID", value=default_pid, placeholder="e.g., P-001")
        with f2:
            event_filter = st.selectbox("Filter by Event Type", options=ALL_EVENTS)
        with f3:
            date_filter = st.text_input("Filter by Date (YYYY-MM-DD)", placeholder="e.g., 2026-12-19")

    logs = get_audit_logs(
        patient_id=patient_filter or None,
        event_type=event_filter,
        date_filter=date_filter or None,
        limit=500,
    )

    st.markdown(f"**Showing {len(logs)} audit record(s)**")
    if not logs:
        st.info("No audit records match the current filters.")
        return

    df = pd.DataFrame(
        [
            {
                "Event ID": r["event_id"],
                "Timestamp": format_timestamp(r["timestamp"]),
                "Patient ID": r["patient_id"] or "SYSTEM",
                "Event Type": r["event_type"],
                "Previous Value": r["previous_value"] or "—",
                "New Value": r["new_value"] or "—",
                "Reason": r["reason"] or "—",
                "Actor": r["actor"],
            }
            for r in logs
        ]
    )
    st.dataframe(df, use_container_width=True, hide_index=True)

    csv_data = df.to_csv(index=False).encode("utf-8")
    st.download_button(
        label="Export Filtered Audit Log (CSV)",
        data=csv_data,
        file_name="carepriority_audit_log.csv",
        mime="text/csv",
    )
