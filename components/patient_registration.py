"""Patient registration intake form component."""

from __future__ import annotations

from datetime import datetime, timezone

import streamlit as st

from gemini_service import is_gemini_configured
from patient_service import register_patient
from utils.formatting import format_timestamp, priority_badge_html


def render_patient_registration(navigate) -> None:
    st.markdown("## Register New Patient")
    st.caption(
        "Quick emergency intake form. Blank or unavailable fields are permitted — "
        "missing information is explicitly flagged and NEVER treated as normal."
    )

    if not is_gemini_configured():
        st.markdown(
            "<div class='tf-subtle-note'>Advisory AI service is currently offline. "
            "Patients are still saved and prioritized using configured triage rules.</div>",
            unsafe_allow_html=True,
        )

    with st.form("patient_registration_form", clear_on_submit=False):
        st.markdown("#### 1. Patient Identity & Arrival")
        c1, c2, c3, c4 = st.columns([2, 1, 1.2, 1.6])
        with c1:
            name_or_id = st.text_input("Patient Name or Demo Identifier", placeholder="e.g., Demo Walk-In A")
        with c2:
            age = st.text_input("Age (years)", placeholder="Leave blank if unknown")
        with c3:
            sex = st.selectbox("Sex", ["", "Female", "Male", "Other / Unspecified", "Unknown"])
        with c4:
            default_arrival = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%dT%H:%M")
            arrival_time = st.text_input("Arrival Time (ISO)", value=default_arrival)

        st.markdown("#### 2. Presenting Complaint & Symptoms")
        col_a, col_b = st.columns([1.6, 1])
        with col_a:
            complaint = st.text_input(
                "Primary Complaint",
                placeholder="e.g., Chest pain and shortness of breath",
            )
        with col_b:
            symptom_onset = st.text_input("Symptom Onset", placeholder="e.g., 30 minutes ago")

        symptoms = st.text_area(
            "Reported Symptoms",
            placeholder="Describe reported symptoms (leave blank if unavailable)",
            height=70,
        )

        st.markdown("#### 3. Vital Signs (Leave Blank If Unavailable)")
        v1, v2, v3, v4, v5, v6 = st.columns(6)
        with v1:
            heart_rate = st.text_input("Heart Rate (bpm)", placeholder="e.g., 96")
        with v2:
            blood_pressure = st.text_input("BP (SYS/DIA)", placeholder="e.g., 128/82")
        with v3:
            spo2 = st.text_input("SpO2 (%)", placeholder="e.g., 98")
        with v4:
            respiratory_rate = st.text_input("Resp Rate (/min)", placeholder="e.g., 18")
        with v5:
            temperature = st.text_input("Temp (°C)", placeholder="e.g., 37.2")
        with v6:
            pain_severity = st.text_input("Pain (0–10)", placeholder="e.g., 5")

        st.markdown("#### 4. Medical Context & Notes")
        m1, m2 = st.columns(2)
        with m1:
            medical_history = st.text_area("Relevant Medical History", height=65)
            allergies = st.text_input("Allergies", placeholder="e.g., Penicillin / NKDA / Unknown")
        with m2:
            existing_conditions = st.text_area("Existing Conditions", height=65)
            medications = st.text_input("Current Medications", placeholder="e.g., Metformin / None / Unknown")

        additional_notes = st.text_area(
            "Additional Intake Notes",
            placeholder="Any observations from intake desk or ambulance handover",
            height=65,
        )

        run_ai = st.checkbox(
            "Run Gemini AI-assisted intake analysis on submit",
            value=True,
            help="Calls Gemini for structured non-diagnostic intake observations. Rules engine always runs independently.",
        )

        submitted = st.form_submit_button("Register Patient & Evaluate", type="primary")

    if submitted:
        raw_payload = {
            "name_or_identifier": name_or_id,
            "age": age,
            "sex": sex,
            "arrival_time": arrival_time,
            "complaint": complaint,
            "symptoms": symptoms,
            "symptom_onset": symptom_onset,
            "pain_severity": pain_severity,
            "heart_rate": heart_rate,
            "blood_pressure": blood_pressure,
            "spo2": spo2,
            "respiratory_rate": respiratory_rate,
            "temperature": temperature,
            "medical_history": medical_history,
            "existing_conditions": existing_conditions,
            "allergies": allergies,
            "medications": medications,
            "additional_notes": additional_notes,
        }

        with st.spinner("Saving patient record, applying triage rules, and running AI analysis..." if run_ai else "Saving patient record and applying triage rules..."):
            result = register_patient(
                raw_payload,
                actor=st.session_state.get("staff_actor", "Intake Nurse"),
                run_ai=run_ai,
                is_demo=False,
            )

        if not result["ok"]:
            st.error("Please fix the validation issues below:")
            for err in result["errors"]:
                st.write(f"- {err}")
            return

        patient = result["patient"]
        ai_res = result.get("ai_result")
        st.session_state["selected_patient_id"] = patient["patient_id"]

        st.success(f"Patient **{patient['patient_id']}** registered and added to the live queue.")

        with st.container(border=True):
            h1, h2 = st.columns([3, 1.5])
            with h1:
                st.markdown(f"### {patient['patient_id']} — {patient.get('name_or_identifier')}")
                st.caption(f"Arrival: {format_timestamp(patient['arrival_time'])} · Complaint: {patient.get('complaint') or 'Not recorded'}")
            with h2:
                st.markdown(priority_badge_html(patient["current_review_status"]), unsafe_allow_html=True)

            if patient["warning_flags"]:
                st.markdown("**Warning Flags:** " + " · ".join(patient["warning_flags"]))
            if patient["missing_information"]:
                st.markdown(
                    "<div class='tf-subtle-note'><strong>Missing Information (never treated as normal — REVIEW REQUIRED if critical):</strong> "
                    + ", ".join(patient["missing_information"])
                    + "</div>",
                    unsafe_allow_html=True,
                )

            if ai_res:
                if ai_res["ok"] and ai_res["analysis"]:
                    analysis = ai_res["analysis"]
                    st.markdown(
                        f"<div class='tf-ai-inline'>"
                        f"<div style='font-size:0.78rem;color:#64748B;font-weight:600;margin-bottom:4px;'>"
                        f"AI-ASSISTED OBSERVATIONS · Advisory only, non-diagnostic</div>"
                        f"<div style='color:#0F172A;'>{analysis.get('complaint_summary') or '—'}</div>"
                        f"</div>",
                        unsafe_allow_html=True,
                    )
                    if analysis.get("potential_warning_signs"):
                        st.markdown("**Potential warning signs:** " + "; ".join(analysis["potential_warning_signs"]))
                    if analysis.get("contradictory_information"):
                        st.markdown("**Contradictory info:** " + "; ".join(analysis["contradictory_information"]))
                    st.caption(f"Explanation: {analysis.get('review_explanation', '')}")
                    st.caption(f"Uncertainty: {analysis.get('uncertainty', '')}")
                else:
                    st.markdown(
                        f"<div class='tf-subtle-note'>Advisory AI notes unavailable ({ai_res.get('error')}). "
                        "Patient record is saved intact and prioritized using configured triage rules.</div>",
                        unsafe_allow_html=True,
                    )

            btn_a, btn_b, _ = st.columns([1.4, 1.4, 3])
            with btn_a:
                if st.button("Open Patient Details", type="primary", use_container_width=True):
                    navigate("Patient Details")
            with btn_b:
                if st.button("View Live Queue", use_container_width=True):
                    navigate("Live Triage Queue")
