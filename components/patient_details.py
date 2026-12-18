"""Dedicated Patient Details view separating reported info, AI observations, and staff decisions."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from audit_service import get_audit_logs
from config import PRIORITY_REVIEWED, REVIEW_PRIORITIES
from patient_service import (
    delete_patient,
    get_patient,
    get_patient_assessments,
    get_queue_patients,
    get_vital_history,
    mark_patient_reviewed,
    override_patient_priority,
    retry_ai_analysis,
)
from utils.formatting import (
    ai_status_label,
    format_timestamp,
    format_vital,
    priority_badge_html,
)


@st.dialog("Confirm Delete Patient")
def _confirm_delete_dialog(patient_id: str, name: str, actor: str, navigate) -> None:
    st.error(
        f"Permanently delete **{patient_id}** ({name}) along with its vital history and assessments? "
        "This action will be recorded in the audit log."
    )
    reason = st.text_input("Reason for Deletion (optional)", value="Removed by staff from Patient Details")
    c1, c2 = st.columns(2)
    with c1:
        if st.button("Yes, Delete Patient", type="primary", use_container_width=True):
            res = delete_patient(patient_id, actor=actor, reason=reason)
            if res["ok"]:
                st.session_state.pop("selected_patient_id", None)
                if st.session_state.get("last_emergency_patient") == patient_id:
                    st.session_state.pop("last_emergency_patient", None)
                st.session_state["queue_flash"] = f"Deleted patient record **{patient_id}** and logged event in Audit History."
                navigate("Live Triage Queue")
            else:
                st.error(res["error"])
    with c2:
        if st.button("Cancel", use_container_width=True):
            st.rerun()


def render_patient_details(navigate) -> None:
    all_patients = get_queue_patients()
    if not all_patients:
        st.info("No patients available. Register a patient or load demo data first.")
        return

    ids = [p["patient_id"] for p in all_patients]
    selected_id = st.session_state.get("selected_patient_id")
    if selected_id not in ids:
        selected_id = ids[0]

    sel_col, back_col = st.columns([3, 1])
    with sel_col:
        chosen = st.selectbox(
            "Select Patient",
            options=ids,
            index=ids.index(selected_id),
            format_func=lambda pid: next(
                (f"{p['patient_id']} — {p.get('complaint') or 'No complaint'} ({p['current_review_status']})" for p in all_patients if p["patient_id"] == pid),
                pid,
            ),
        )
        st.session_state["selected_patient_id"] = chosen
    with back_col:
        st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
        if st.button("← Back to Queue", use_container_width=True):
            navigate("Live Triage Queue")

    patient = get_patient(chosen)
    if not patient:
        st.error("Patient record not found.")
        return

    actor = st.session_state.get("staff_actor", "Attending Clinician")

    # Header card
    with st.container(border=True):
        h1, h2 = st.columns([3.2, 1.8])
        with h1:
            demo_label = " · Synthetic Demo Record" if patient.get("is_demo") else ""
            st.markdown(f"## {patient['patient_id']} — {patient.get('name_or_identifier') or 'Unnamed'}")
            st.caption(
                f"Arrived: {format_timestamp(patient['arrival_time'])} · "
                f"Last Updated: {format_timestamp(patient['updated_at'])} · "
                f"Last Reassessed: {format_timestamp(patient.get('last_reassessment_at'))}"
                f"{demo_label}"
            )
        with h2:
            st.markdown(
                "<div style='text-align:right;margin-top:6px;'>"
                + priority_badge_html(patient["current_review_status"])
                + "</div>",
                unsafe_allow_html=True,
            )
            if patient["staff_override"]:
                st.markdown(
                    f"<div style='text-align:right;font-size:0.82rem;color:#0F2942;margin-top:4px;'>"
                    f"<strong>Staff Override:</strong> {patient['staff_assigned_priority']}"
                    f"</div>",
                    unsafe_allow_html=True,
                )

        if patient.get("needs_reassessment"):
            st.error("Reassessment Alert: new information or elevated warning flags require staff review.")

        act1, act2, act3, act4, act5 = st.columns(5)
        with act1:
            if st.button("Reassess / Vitals", type="primary", use_container_width=True):
                navigate("Patient Reassessment")
        with act2:
            if st.button(
                "Mark Reviewed",
                disabled=(patient["current_review_status"] == PRIORITY_REVIEWED),
                use_container_width=True,
            ):
                mark_patient_reviewed(chosen, actor=actor, notes="Marked reviewed from Patient Details.")
                st.success(f"{chosen} marked as Reviewed.")
                st.rerun()
        with act3:
            if st.button("Retry Gemini", use_container_width=True):
                with st.spinner("Requesting structured analysis from Gemini..."):
                    res = retry_ai_analysis(chosen, actor=actor)
                if res["ok"]:
                    st.success("Gemini AI analysis completed and saved.")
                else:
                    st.error(f"AI analysis unavailable: {res.get('error')}")
                st.rerun()
        with act4:
            if st.button("Patient Audit", use_container_width=True):
                st.session_state["audit_patient_filter"] = chosen
                navigate("Audit History")
        with act5:
            if st.button("Delete Record", use_container_width=True):
                _confirm_delete_dialog(
                    chosen,
                    patient.get("name_or_identifier") or "Unnamed",
                    actor,
                    navigate,
                )

    st.divider()

    # Clear separation of: 1) Patient-Reported Info, 2) AI-Generated Observations, 3) Staff Decisions
    col_reported, col_ai = st.columns(2)

    with col_reported:
        st.markdown("### 1. Patient-Reported Information")
        with st.container(border=True):
            st.markdown(f"**Primary Complaint:** {patient.get('complaint') or 'Not recorded (Missing)'}")
            st.markdown(f"**Reported Symptoms:** {patient.get('symptoms') or 'Not recorded'}")
            st.markdown(f"**Symptom Onset:** {patient.get('symptom_onset') or 'Not recorded'}")
            st.markdown(f"**Age / Sex:** {patient['age'] if patient['age'] is not None else 'Not recorded'} / {patient.get('sex') or 'Not recorded'}")

            st.markdown("#### Current Vital Signs")
            v_df = pd.DataFrame(
                [
                    {"Vital Sign": "Heart Rate", "Reading": format_vital(patient.get("heart_rate"), "bpm")},
                    {"Vital Sign": "Blood Pressure", "Reading": format_vital(patient.get("blood_pressure"), "mmHg")},
                    {"Vital Sign": "Oxygen Saturation (SpO2)", "Reading": format_vital(patient.get("spo2"), "%")},
                    {"Vital Sign": "Respiratory Rate", "Reading": format_vital(patient.get("respiratory_rate"), "breaths/min")},
                    {"Vital Sign": "Body Temperature", "Reading": format_vital(patient.get("temperature"), "°C")},
                    {"Vital Sign": "Pain Severity", "Reading": format_vital(patient.get("pain_severity"), "/10")},
                ]
            )
            st.dataframe(v_df, use_container_width=True, hide_index=True)

            st.markdown("#### Relevant Medical History")
            st.markdown(f"- **History:** {patient.get('medical_history') or 'Not recorded'}")
            st.markdown(f"- **Existing Conditions:** {patient.get('existing_conditions') or 'Not recorded'}")
            st.markdown(f"- **Allergies:** {patient.get('allergies') or 'Not recorded'}")
            st.markdown(f"- **Medications:** {patient.get('medications') or 'Not recorded'}")
            st.markdown(f"- **Additional Notes:** {patient.get('additional_notes') or 'None'}")

            if patient["missing_information"]:
                st.warning(
                    "**Missing Information (NOT treated as normal):** "
                    + ", ".join(patient["missing_information"])
                )

    assessments = get_patient_assessments(chosen)
    latest_ai_assessment = next((a for a in assessments if a.get("ai_analysis")), None)

    with col_ai:
        st.markdown("### 2. AI-Generated Observations (Advisory)")
        with st.container(border=True):
            st.caption(f"Latest AI status: **{ai_status_label(patient.get('ai_status'))}** · Non-diagnostic support only")

            if patient["warning_flags"]:
                st.markdown("#### Rule-Engine & Review Warning Flags")
                for flag in patient["warning_flags"]:
                    st.markdown(f"- {flag}")
            else:
                st.info("No threshold warning flags triggered by the configured rules on recorded values.")

            st.divider()

            if latest_ai_assessment and latest_ai_assessment.get("ai_analysis"):
                ai = latest_ai_assessment["ai_analysis"]
                st.markdown(f"**Complaint Summary:** {ai.get('complaint_summary') or '—'}")
                if ai.get("reported_symptoms"):
                    st.markdown("**Extracted Symptoms:** " + ", ".join(ai["reported_symptoms"]))
                if ai.get("potential_warning_signs"):
                    st.markdown("**Potential Warning Signs:**")
                    for w in ai["potential_warning_signs"]:
                        st.markdown(f"- {w}")
                if ai.get("missing_information"):
                    st.markdown("**AI-Noted Missing Info:** " + ", ".join(ai["missing_information"]))
                if ai.get("contradictory_information"):
                    st.markdown("**Contradictory Info:** " + "; ".join(ai["contradictory_information"]))
                if ai.get("review_flags"):
                    st.markdown("**Review Flags:** " + " · ".join(ai["review_flags"]))
                st.markdown(f"**Review Explanation:** {ai.get('review_explanation') or '—'}")
                st.info(f"**Uncertainty / Limitations:** {ai.get('uncertainty') or 'Further clinical assessment required.'}")
                st.caption(f"AI snapshot recorded: {format_timestamp(latest_ai_assessment['created_at'])}")
            else:
                st.warning(
                    "No Gemini AI analysis stored yet for this patient. "
                    "Click **Retry Gemini Analysis** above to generate structured observations."
                )

    st.divider()

    # Section 3: Staff Decisions & Override Form
    st.markdown("### 3. Staff Decisions & Manual Priority Override")
    d1, d2 = st.columns([1.2, 1.8])
    with d1:
        with st.container(border=True):
            st.markdown(f"**Current Review Priority:** {patient['current_review_priority']}")
            st.markdown(f"**Current Review Status:** {patient['current_review_status']}")
            st.markdown(f"**Staff Override Active:** {'Yes' if patient['staff_override'] else 'No'}")
            if patient["staff_override"]:
                st.markdown(f"**Staff-Assigned Priority:** {patient.get('staff_assigned_priority')}")
                st.markdown(f"**Override Reason:** {patient.get('override_reason')}")
                st.markdown(f"**Override By:** {patient.get('override_actor')}")

    with d2:
        with st.form(f"override_form_{chosen}"):
            st.markdown("#### Override Review Priority")
            new_priority = st.selectbox(
                "New Review Priority",
                options=REVIEW_PRIORITIES + [PRIORITY_REVIEWED],
                index=0,
            )
            override_actor = st.text_input("Staff Identifier", value=actor)
            override_reason = st.text_area(
                "Reason for Override (Required)",
                placeholder="Document clinical or operational reason for overriding the queue priority...",
                height=75,
            )
            submitted = st.form_submit_button("Apply Staff Override", type="primary")
            if submitted:
                res = override_patient_priority(
                    patient_id=chosen,
                    new_priority=new_priority,
                    reason=override_reason,
                    actor=override_actor,
                )
                if res["ok"]:
                    st.success(f"Priority overridden to **{new_priority}** and logged in audit history.")
                    st.rerun()
                else:
                    st.error(res["error"])

    st.divider()

    # Histories in tabs
    tab_vitals, tab_assess, tab_override = st.tabs(
        ["Reassessment & Vital History", "Assessment Snapshots", "Audit & Override History"]
    )

    with tab_vitals:
        history = get_vital_history(chosen)
        if history:
            for item in history:
                with st.container(border=True):
                    st.markdown(
                        f"**{format_timestamp(item['created_at'])}** · By: {item.get('actor') or 'Staff'}"
                    )
                    if item.get("notes"):
                        st.caption(f"Notes: {item['notes']}")
                    prev_v = item.get("previous_vitals") or {}
                    upd_v = item.get("updated_vitals") or {}
                    comp_rows = [
                        {
                            "Field": k.replace("_", " ").title(),
                            "Previous": "Not recorded" if prev_v.get(k) is None else str(prev_v.get(k)),
                            "Updated": "Not recorded" if upd_v.get(k) is None else str(upd_v.get(k)),
                        }
                        for k in ["heart_rate", "blood_pressure", "spo2", "respiratory_rate", "temperature", "pain_severity"]
                    ]
                    st.dataframe(pd.DataFrame(comp_rows), use_container_width=True, hide_index=True)
        else:
            st.caption("No reassessment vital sign changes recorded yet.")

    with tab_assess:
        if assessments:
            df_a = pd.DataFrame(
                [
                    {
                        "Time": format_timestamp(a["created_at"]),
                        "Type": a["assessment_type"],
                        "AI Status": ai_status_label(a["ai_status"]),
                        "Warnings": len(a["warning_flags"]),
                        "Missing": len(a["missing_information"]),
                        "Explanation": a.get("review_explanation") or "—",
                    }
                    for a in assessments
                ]
            )
            st.dataframe(df_a, use_container_width=True, hide_index=True)
        else:
            st.caption("No assessments recorded yet.")

    with tab_override:
        p_logs = get_audit_logs(patient_id=chosen, limit=50)
        if p_logs:
            df_l = pd.DataFrame(
                [
                    {
                        "Time": format_timestamp(r["timestamp"]),
                        "Event": r["event_type"],
                        "Previous": r["previous_value"] or "—",
                        "New": r["new_value"] or "—",
                        "Reason": r["reason"] or "—",
                        "Actor": r["actor"],
                    }
                    for r in p_logs
                ]
            )
            st.dataframe(df_l, use_container_width=True, hide_index=True)
        else:
            st.caption("No audit records for this patient yet.")
