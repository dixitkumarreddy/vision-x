"""Rapid Emergency Registration with safe doctor allocation & reallocation."""

from __future__ import annotations

import streamlit as st

from patient_service import get_patient, register_emergency_patient
from utils.formatting import format_timestamp, priority_badge_html, status_pill_html


def render_emergency_registration(navigate) -> None:
    st.markdown(
        """
        <div style="background:#FEF2F2;border:1px solid #FECACA;border-left:5px solid #DC2626;
                    border-radius:14px;padding:14px 18px;margin-bottom:16px;">
          <div style="font-size:1.22rem;font-weight:700;color:#991B1B;">
            Emergency Registration
          </div>
          <div style="font-size:0.88rem;color:#7F1D1D;margin-top:3px;">
            Immediate fast-track intake. Saves directly to SQLite with <strong>EMERGENCY</strong> priority
            at the <strong>absolute top</strong> of the queue (zero Gemini API wait). Automatically checks
            for an available doctor or a safely interruptible lower-urgency review.
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.form("emergency_registration_form", clear_on_submit=True):
        c1, c2 = st.columns([2.2, 1])
        with c1:
            patient_name = st.text_input(
                "Patient Name *",
                placeholder="e.g., Walk-in Trauma Case / John Doe",
            )
        with c2:
            age = st.text_input(
                "Age (optional)",
                placeholder="e.g., 58",
            )

        condition = st.text_input(
            "Emergency / Condition *",
            placeholder="e.g., Cardiac arrest, severe bleeding, unresponsive, anaphylaxis",
        )
        notes = st.text_area(
            "Notes (optional)",
            placeholder="Immediate visual observations, arrival mode, accompanying family/EMS details...",
            height=90,
        )
        auto_alloc = st.checkbox(
            "Auto-assign available doctor or safely pause a stable lower-urgency review if all doctors are busy",
            value=True,
            help="Safety rule: critical, urgent, and unverified (REVIEW REQUIRED) assessments are NEVER automatically interrupted.",
        )

        submitted = st.form_submit_button(
            "Register EMERGENCY Patient Immediately",
            type="primary",
            use_container_width=True,
        )

    if submitted:
        actor = st.session_state.get("staff_actor", "Emergency Intake")
        result = register_emergency_patient(
            name_or_identifier=patient_name,
            age=age,
            condition=condition,
            notes=notes,
            actor=actor,
            auto_allocate=auto_alloc,
        )
        if not result["ok"]:
            st.error("Could not register emergency patient:")
            for err in result["errors"]:
                st.write(f"- {err}")
            return

        patient = result["patient"]
        st.session_state["last_emergency_patient"] = patient["patient_id"]
        st.session_state["last_emergency_realloc"] = result.get("reallocation")
        st.session_state["selected_patient_id"] = patient["patient_id"]

    last_em_id = st.session_state.get("last_emergency_patient")
    if last_em_id:
        saved = get_patient(last_em_id)
        realloc = st.session_state.get("last_emergency_realloc")
        if saved:
            st.success(
                f"EMERGENCY patient **{saved['patient_id']}** ({saved['name_or_identifier']}) "
                "registered immediately and prioritized at the top of the queue."
            )

            if realloc:
                action = realloc.get("action")
                if action == "assigned_available":
                    st.info(f"**Direct Doctor Assignment:** {realloc.get('message')}")
                elif action == "reallocated":
                    st.markdown(
                        f"<div style='background:#FFFBEB;border:1px solid #FDE68A;border-left:4px solid #D97706;"
                        f"border-radius:10px;padding:12px 15px;color:#78350F;font-size:0.9rem;margin:8px 0 12px 0;'>"
                        f"<strong>Safe Emergency Reallocation Performed:</strong> {realloc.get('message')} "
                        f"All previous data and progress for <strong>{realloc.get('paused_patient_id')}</strong> were preserved (status: <strong>PAUSED</strong>)."
                        f"</div>",
                        unsafe_allow_html=True,
                    )
                elif action == "needs_staff_review":
                    st.markdown(
                        f"<div style='background:#FEF2F2;border:1px solid #FECACA;border-left:4px solid #DC2626;"
                        f"border-radius:10px;padding:12px 15px;color:#991B1B;font-size:0.9rem;margin:8px 0 12px 0;'>"
                        f"<strong>Immediate Staff Review Required:</strong> {realloc.get('message')}"
                        f"</div>",
                        unsafe_allow_html=True,
                    )

            with st.container(border=True):
                h1, h2 = st.columns([3, 1.5])
                with h1:
                    st.markdown(f"### {saved['patient_id']} — {saved['name_or_identifier']}")
                    st.markdown(f"**Emergency / Condition:** {saved.get('complaint')}")
                    st.caption(
                        f"Age: {saved['age'] if saved['age'] is not None else 'Not recorded'} · "
                        f"Arrived: {format_timestamp(saved['arrival_time'])} · "
                        f"Doctor: {saved.get('assigned_doctor_id') or 'Pending assignment'}"
                    )
                    if saved.get("additional_notes"):
                        st.caption(f"Notes: {saved['additional_notes']}")
                with h2:
                    st.markdown(
                        status_pill_html(saved["workflow_status"])
                        + "<div style='height:6px;'></div>"
                        + priority_badge_html(saved["current_review_status"]),
                        unsafe_allow_html=True,
                    )

                b1, b2, b3 = st.columns(3)
                with b1:
                    if st.button("Doctor Management", type="primary", use_container_width=True):
                        st.session_state.pop("last_emergency_patient", None)
                        st.session_state.pop("last_emergency_realloc", None)
                        navigate("Doctor Management")
                with b2:
                    if st.button("Live Triage Queue", use_container_width=True):
                        st.session_state.pop("last_emergency_patient", None)
                        st.session_state.pop("last_emergency_realloc", None)
                        navigate("Live Triage Queue")
                with b3:
                    if st.button("Patient Details", use_container_width=True):
                        st.session_state.pop("last_emergency_patient", None)
                        st.session_state.pop("last_emergency_realloc", None)
                        navigate("Patient Details")
