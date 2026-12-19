"""Dynamic patient reassessment workflow component."""

from __future__ import annotations

import streamlit as st

from patient_service import get_patient, get_queue_patients, reassess_patient
from utils.formatting import format_timestamp, priority_badge_html


def _str_or_empty(val) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val)


def render_reassessment(navigate) -> None:
    st.markdown("## Dynamic Patient Reassessment")
    st.caption(
        "Update vital signs, symptoms, or new clinical observations. Previous readings are preserved, "
        "triage rules re-run automatically, and staff-assigned overrides are never silently downgraded."
    )

    patients = get_queue_patients()
    if not patients:
        st.info("No patients available to reassess. Register a patient or load demo data first.")
        return

    ids = [p["patient_id"] for p in patients]
    selected_id = st.session_state.get("selected_patient_id")
    if selected_id not in ids:
        selected_id = ids[0]

    chosen = st.selectbox(
        "Select Patient to Reassess",
        options=ids,
        index=ids.index(selected_id),
        format_func=lambda pid: next(
            (f"{p['patient_id']} — {p.get('complaint') or 'No complaint'} [{p['current_review_status']}]" for p in patients if p["patient_id"] == pid),
            pid,
        ),
    )
    st.session_state["selected_patient_id"] = chosen

    patient = get_patient(chosen)
    if not patient:
        st.error("Patient not found.")
        return

    with st.container(border=True):
        c1, c2 = st.columns([3, 1.5])
        with c1:
            st.markdown(f"**Current Patient:** {patient['patient_id']} — {patient.get('name_or_identifier')}")
            st.caption(
                f"Current Status: {patient['current_review_status']} · "
                f"Last Reassessed: {format_timestamp(patient.get('last_reassessment_at'))}"
            )
            if patient["staff_override"]:
                st.info(
                    f"Staff override active ({patient['staff_assigned_priority']}). "
                    "New readings will NOT silently downgrade this priority; escalations will trigger an alert."
                )
        with c2:
            st.markdown(priority_badge_html(patient["current_review_status"]), unsafe_allow_html=True)

    with st.form(f"reassess_form_{chosen}"):
        st.markdown("#### Updated Vital Signs (Leave Blank If Still Unavailable)")
        v1, v2, v3 = st.columns(3)
        with v1:
            hr = st.text_input("Heart Rate (bpm)", value=_str_or_empty(patient.get("heart_rate")))
        with v2:
            bp = st.text_input("BP (SYS/DIA)", value=_str_or_empty(patient.get("blood_pressure")))
        with v3:
            spo2 = st.text_input("SpO2 (%)", value=_str_or_empty(patient.get("spo2")))
        v4, v5, v6 = st.columns(3)
        with v4:
            rr = st.text_input("Resp Rate (/min)", value=_str_or_empty(patient.get("respiratory_rate")))
        with v5:
            temp = st.text_input("Temp (°C)", value=_str_or_empty(patient.get("temperature")))
        with v6:
            pain = st.text_input("Pain (0–10)", value=_str_or_empty(patient.get("pain_severity")))

        st.markdown("#### Updated Complaint, Symptoms & Observations")
        complaint = st.text_input("Primary Complaint", value=patient.get("complaint") or "")
        symptoms = st.text_area("Reported Symptoms", value=patient.get("symptoms") or "", height=70)
        medical_history = st.text_area("Additional Medical History", value=patient.get("medical_history") or "", height=65)
        notes = st.text_area(
            "Reassessment / Condition Change Notes",
            placeholder="Describe any worsening, new symptoms, or bedside observations...",
            height=70,
        )

        run_ai = st.checkbox("Request updated Gemini AI-assisted analysis", value=True)
        actor = st.text_input("Reassessed By (Staff Identifier)", value=st.session_state.get("staff_actor", "Triage Nurse"))

        submitted = st.form_submit_button("Submit Reassessment & Refresh Queue", type="primary")

    if submitted:
        updates = {
            "heart_rate": hr,
            "blood_pressure": bp,
            "spo2": spo2,
            "respiratory_rate": rr,
            "temperature": temp,
            "pain_severity": pain,
            "complaint": complaint,
            "symptoms": symptoms,
            "medical_history": medical_history,
            "additional_notes": notes if notes.strip() else patient.get("additional_notes"),
        }

        with st.spinner("Saving reassessment, preserving prior readings, and refreshing triage queue..."):
            result = reassess_patient(
                patient_id=chosen,
                updates=updates,
                actor=actor,
                notes=notes.strip() or None,
                run_ai=run_ai,
            )

        if not result["ok"]:
            st.error("Validation failed:")
            for err in result["errors"]:
                st.write(f"- {err}")
            return

        updated = result["patient"]
        if result["escalated"]:
            st.error(
                f"ESCALATION ALERT: **{chosen}** requires urgent staff attention! "
                f"Previous: {result['previous_status']} → Current: {result['new_status']}."
            )
        else:
            st.success(
                f"Reassessment saved for **{chosen}**. "
                f"Status: {result['previous_status']} → {result['new_status']}. "
                f"Queue refreshed."
            )

        if updated["warning_flags"]:
            st.markdown("**Active Warning Flags:** " + " · ".join(updated["warning_flags"]))

        ai_res = result.get("ai_result")
        if ai_res:
            if ai_res["ok"] and ai_res["analysis"]:
                st.markdown(
                    f"<div class='tf-ai-inline'><strong>Advisory AI summary:</strong> {ai_res['analysis'].get('complaint_summary', '')}</div>",
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f"<div class='tf-subtle-note'>Advisory AI notes unavailable ({ai_res.get('error')}). "
                    "Reassessment and rule-based queue updates were saved safely.</div>",
                    unsafe_allow_html=True,
                )

        c_a, c_b, _ = st.columns([1.4, 1.4, 3])
        with c_a:
            if st.button("Open Patient Details", type="primary", use_container_width=True):
                navigate("Patient Details")
        with c_b:
            if st.button("View Updated Queue", use_container_width=True):
                navigate("Live Triage Queue")
