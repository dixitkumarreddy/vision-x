"""Dedicated REVIEW REQUIRED view for incomplete and uncertain intake records."""

from __future__ import annotations

import streamlit as st

from patient_service import get_queue_patients
from utils.formatting import format_timestamp, priority_badge_html, status_pill_html


def render_review_required(navigate) -> None:
    st.markdown("## Review Required Patients")
    st.caption(
        "Patients flagged because important clinical information is missing or uncertain. "
        "Missing data is never treated as normal, and high-urgency risks remain preserved."
    )

    flagged = get_queue_patients(warning_filter="Review Required")
    active = [p for p in flagged if p["current_review_status"] != "Reviewed"]

    if not active:
        st.markdown(
            "<div class='tf-empty'>No active REVIEW REQUIRED cases. All incoming records currently have core intake fields recorded.</div>",
            unsafe_allow_html=True,
        )
        return

    st.markdown(f"**{len(active)} active patient(s) requiring information verification**")

    for p in active:
        pid = p["patient_id"]
        with st.container(border=True):
            c1, c2, c3 = st.columns([3.4, 1.8, 1.6])
            with c1:
                st.markdown(
                    f"<div style='font-size:1.02rem;font-weight:700;color:#0F2942;'>"
                    f"{pid} — {p.get('name_or_identifier') or 'Unnamed'}</div>"
                    f"<div style='font-size:0.88rem;color:#334155;margin-top:2px;'>"
                    f"{p.get('complaint') or 'Primary complaint missing'}</div>",
                    unsafe_allow_html=True,
                )
                explanation = p.get("missing_explanation") or (
                    "Missing fields: " + ", ".join(p["missing_information"][:6])
                )
                st.markdown(
                    f"<div style='font-size:0.83rem;color:#64748B;margin-top:6px;'>"
                    f"{explanation}</div>"
                    f"<div style='font-size:0.78rem;color:#94A3B8;margin-top:4px;'>"
                    f"Arrived {format_timestamp(p['arrival_time'])} · {len(p['missing_information'])} missing field(s)</div>",
                    unsafe_allow_html=True,
                )
            with c2:
                st.markdown(
                    status_pill_html(p["workflow_status"])
                    + "<div style='height:6px;'></div>"
                    + priority_badge_html(p["current_review_status"]),
                    unsafe_allow_html=True,
                )
                if p.get("assigned_doctor_id"):
                    st.caption(f"Assigned: {p['assigned_doctor_id']}")
            with c3:
                if st.button("Complete & Reassess", key=f"rr_fix_{pid}", type="primary", use_container_width=True):
                    st.session_state["selected_patient_id"] = pid
                    navigate("Patient Reassessment")
                if st.button("Open Details", key=f"rr_det_{pid}", use_container_width=True):
                    st.session_state["selected_patient_id"] = pid
                    navigate("Patient Details")
