"""Rapid Emergency Registration component (no Gemini API dependency)."""

from __future__ import annotations

import streamlit as st

from patient_service import register_emergency_patient
from utils.formatting import format_timestamp, priority_badge_html


def render_emergency_registration(navigate) -> None:
    st.markdown(
        """
        <div style="background:#FEF2F2;border:1px solid #EF4444;border-left:6px solid #DC2626;
                    border-radius:10px;padding:14px 18px;margin-bottom:16px;">
          <div style="font-size:1.25rem;font-weight:700;color:#991B1B;">
            Emergency Registration
          </div>
          <div style="font-size:0.88rem;color:#7F1D1D;margin-top:3px;">
            Immediate fast-track intake. Saves directly to SQLite with <strong>EMERGENCY</strong> priority
            at the <strong>absolute top</strong> of the Live Triage Queue. Works completely without Gemini API.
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
        )
        if not result["ok"]:
            st.error("Could not register emergency patient:")
            for err in result["errors"]:
                st.write(f"- {err}")
            return

        patient = result["patient"]
        st.session_state["last_emergency_patient"] = patient["patient_id"]
        st.session_state["selected_patient_id"] = patient["patient_id"]

    last_em_id = st.session_state.get("last_emergency_patient")
    if last_em_id:
        from patient_service import get_patient

        saved = get_patient(last_em_id)
        if saved:
            st.success(
                f"EMERGENCY patient **{saved['patient_id']}** ({saved['name_or_identifier']}) "
                "registered immediately and pinned at the top of the Live Triage Queue."
            )
            with st.container(border=True):
                h1, h2 = st.columns([3, 1.4])
                with h1:
                    st.markdown(f"### {saved['patient_id']} — {saved['name_or_identifier']}")
                    st.markdown(f"**Emergency / Condition:** {saved.get('complaint')}")
                    st.caption(
                        f"Age: {saved['age'] if saved['age'] is not None else 'Not recorded'} · "
                        f"Arrived: {format_timestamp(saved['arrival_time'])} · "
                        f"Gemini API: Bypassed (Immediate Save)"
                    )
                    if saved.get("additional_notes"):
                        st.caption(f"Notes: {saved['additional_notes']}")
                with h2:
                    st.markdown(priority_badge_html(saved["current_review_status"]), unsafe_allow_html=True)

                b1, b2, _ = st.columns([1.6, 1.6, 3])
                with b1:
                    if st.button("View Live Triage Queue", type="primary", use_container_width=True):
                        st.session_state.pop("last_emergency_patient", None)
                        navigate("Live Triage Queue")
                with b2:
                    if st.button("Open Patient Details", use_container_width=True):
                        st.session_state.pop("last_emergency_patient", None)
                        navigate("Patient Details")
