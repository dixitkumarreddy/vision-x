"""Dedicated Patient Details view with clean inline AI insights (zero yellow boxes)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from audit_service import get_audit_logs
from config import DOCTOR_AVAILABLE, PRIORITY_REVIEWED, REVIEW_PRIORITIES
from doctor_service import assign_patient_to_doctor, complete_doctor_review, get_doctors, release_doctor_assignment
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
    ai_pill_html,
    ai_status_label,
    format_timestamp,
    format_vital,
    priority_badge_html,
    status_pill_html,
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
                st.session_state["queue_flash"] = f"Deleted patient record **{patient_id}**."
                navigate("Live Triage Queue")
            else:
                st.error(res["error"])
    with c2:
        if st.button("Cancel", use_container_width=True):
            st.rerun()


def render_patient_details(navigate) -> None:
    all_patients = get_queue_patients()
    if not all_patients:
        st.markdown("<div class='tf-empty'>No patients available. Register a patient or load demo data first.</div>", unsafe_allow_html=True)
        return

    ids = [p["patient_id"] for p in all_patients]
    selected_id = st.session_state.get("selected_patient_id")
    if selected_id not in ids:
        selected_id = ids[0]

    sel_col, back_col = st.columns([3.4, 1.0])
    with sel_col:
        chosen = st.selectbox(
            "Select Patient",
            options=ids,
            index=ids.index(selected_id),
            format_func=lambda pid: next(
                (f"{p['patient_id']} — {p.get('complaint') or 'No complaint'} [{p['workflow_status']}]"
                 for p in all_patients if p["patient_id"] == pid),
                pid,
            ),
        )
        st.session_state["selected_patient_id"] = chosen
    with back_col:
        st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
        if st.button("← Queue", use_container_width=True):
            navigate("Live Triage Queue")

    patient = get_patient(chosen)
    if not patient:
        st.error("Patient record not found.")
        return

    actor = st.session_state.get("staff_actor", "Attending Clinician")
    doctors = get_doctors()
    available_docs = [d for d in doctors if d["availability_status"] == DOCTOR_AVAILABLE]

    # Header card
    with st.container(border=True):
        h1, h2 = st.columns([3.2, 1.8])
        with h1:
            demo_label = " · Synthetic Demo" if patient.get("is_demo") else ""
            st.markdown(f"## {patient['patient_id']} — {patient.get('name_or_identifier') or 'Unnamed'}")
            st.caption(
                f"Arrived: {format_timestamp(patient['arrival_time'])} · "
                f"Updated: {format_timestamp(patient['updated_at'])} · "
                f"Last Reassessed: {format_timestamp(patient.get('last_reassessment_at'))}"
                f"{demo_label}"
            )
            if patient.get("queue_position_reason"):
                st.caption(f"Queue note: {patient['queue_position_reason']}")
        with h2:
            st.markdown(
                "<div style='text-align:right;margin-top:6px;'>"
                + status_pill_html(patient["workflow_status"])
                + "<div style='height:6px;'></div>"
                + priority_badge_html(patient["current_review_status"])
                + "</div>",
                unsafe_allow_html=True,
            )

        if patient.get("needs_reassessment"):
            st.markdown(
                "<div style='background:#FEF2F2;border-left:3px solid #DC2626;padding:8px 12px;"
                "border-radius:6px;color:#991B1B;font-size:0.86rem;margin:8px 0;'>"
                "<strong>Reassessment Alert:</strong> New information or elevated warning flags require staff review.</div>",
                unsafe_allow_html=True,
            )

        st.markdown("<div style='height:6px;'></div>", unsafe_allow_html=True)
        act1, act2, act3, act4, act5 = st.columns(5)
        with act1:
            if st.button("Reassess / Vitals", type="primary", use_container_width=True):
                navigate("Patient Reassessment")
        with act2:
            if st.button(
                "Mark Completed",
                disabled=(patient["current_review_status"] == PRIORITY_REVIEWED),
                use_container_width=True,
            ):
                mark_patient_reviewed(chosen, actor=actor, notes="Marked completed from Patient Details.")
                st.success(f"{chosen} marked REVIEW COMPLETED.")
                st.rerun()
        with act3:
            if st.button("Refresh AI Notes", use_container_width=True):
                with st.spinner("Updating advisory AI observations..."):
                    res = retry_ai_analysis(chosen, actor=actor)
                if res["ok"]:
                    st.success("Advisory AI observations updated.")
                else:
                    st.markdown(
                        f"<div class='tf-subtle-note'>AI observations unavailable right now ({res.get('error')}). "
                        "Patient record and rule-based priority remain intact.</div>",
                        unsafe_allow_html=True,
                    )
                st.rerun()
        with act4:
            if st.button("Audit Log", use_container_width=True):
                st.session_state["audit_patient_filter"] = chosen
                navigate("Audit History")
        with act5:
            if st.button("Delete Record", use_container_width=True):
                _confirm_delete_dialog(chosen, patient.get("name_or_identifier") or "Unnamed", actor, navigate)

    # Clear two-column clinical view (zero yellow boxes)
    col_reported, col_ai = st.columns([1.1, 1.0], gap="large")

    with col_reported:
        st.markdown("<div class='tf-section-title'>Patient-Reported Information</div>", unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown(f"**Primary Complaint:** {patient.get('complaint') or 'Not recorded'}")
            st.markdown(f"**Reported Symptoms:** {patient.get('symptoms') or 'Not recorded'}")
            st.markdown(f"**Symptom Onset:** {patient.get('symptom_onset') or 'Not recorded'}")
            st.markdown(
                f"**Age / Sex:** {patient['age'] if patient['age'] is not None else 'Not recorded'} / {patient.get('sex') or 'Not recorded'}"
            )

            st.markdown("<hr style='margin:10px 0;border:none;border-top:1px solid #EEF2F6;'>", unsafe_allow_html=True)
            v_df = pd.DataFrame(
                [
                    {"Vital Sign": "Heart Rate", "Reading": format_vital(patient.get("heart_rate"), "bpm")},
                    {"Vital Sign": "Blood Pressure", "Reading": format_vital(patient.get("blood_pressure"), "mmHg")},
                    {"Vital Sign": "SpO2", "Reading": format_vital(patient.get("spo2"), "%")},
                    {"Vital Sign": "Respiratory Rate", "Reading": format_vital(patient.get("respiratory_rate"), "breaths/min")},
                    {"Vital Sign": "Temperature", "Reading": format_vital(patient.get("temperature"), "°C")},
                    {"Vital Sign": "Pain Severity", "Reading": format_vital(patient.get("pain_severity"), "/10")},
                ]
            )
            st.dataframe(v_df, use_container_width=True, hide_index=True)

            st.markdown("<hr style='margin:10px 0;border:none;border-top:1px solid #EEF2F6;'>", unsafe_allow_html=True)
            st.markdown(f"**History:** {patient.get('medical_history') or 'Not recorded'}")
            st.markdown(f"**Existing Conditions:** {patient.get('existing_conditions') or 'Not recorded'}")
            st.markdown(f"**Allergies:** {patient.get('allergies') or 'Not recorded'}")
            st.markdown(f"**Medications:** {patient.get('medications') or 'Not recorded'}")
            if patient.get("additional_notes"):
                st.markdown(f"**Notes:** {patient['additional_notes']}")

            if patient.get("missing_explanation") or patient["missing_information"]:
                st.markdown(
                    "<div class='tf-subtle-note'><strong>Missing Data (never assumed normal):</strong> "
                    + (patient.get("missing_explanation") or ", ".join(patient["missing_information"]))
                    + "</div>",
                    unsafe_allow_html=True,
                )

    assessments = get_patient_assessments(chosen)
    latest_ai = next((a for a in assessments if a.get("ai_analysis")), None)

    with col_ai:
        st.markdown(
            "<div class='tf-section-title'>Assessment & Advisory Insights "
            + ai_pill_html(f"AI · {ai_status_label(patient.get('ai_status'))}")
            + "</div>",
            unsafe_allow_html=True,
        )
        with st.container(border=True):
            if patient["warning_flags"]:
                st.markdown("**Rule-Based Warning Flags**")
                for flag in patient["warning_flags"]:
                    st.markdown(f"- {flag}")
            else:
                st.caption("No rule-threshold warnings triggered on recorded values.")

            st.markdown("<hr style='margin:10px 0;border:none;border-top:1px solid #EEF2F6;'>", unsafe_allow_html=True)

            # Natural inline AI observations (no yellow box!)
            if latest_ai and latest_ai.get("ai_analysis"):
                ai = latest_ai["ai_analysis"]
                st.markdown(
                    f"<div class='tf-ai-inline'>"
                    f"<div style='font-size:0.78rem;color:#64748B;font-weight:600;margin-bottom:4px;'>"
                    f"AI-ASSISTED SUMMARY · Advisory only, not a diagnosis</div>"
                    f"<div style='color:#0F172A;margin-bottom:6px;'>{ai.get('complaint_summary') or '—'}</div>"
                    f"<div style='font-size:0.84rem;color:#475569;'>{ai.get('review_explanation') or ''}</div>"
                    f"</div>",
                    unsafe_allow_html=True,
                )
                if ai.get("potential_warning_signs"):
                    st.markdown("**Potential warning signs noted**")
                    for w in ai["potential_warning_signs"]:
                        st.markdown(f"- {w}")
                if ai.get("contradictory_information"):
                    st.markdown("**Possible inconsistencies**")
                    for c_item in ai["contradictory_information"]:
                        st.markdown(f"- {c_item}")
                if ai.get("missing_information"):
                    st.caption("AI-noted missing info: " + ", ".join(ai["missing_information"]))
                st.caption(
                    f"Uncertainty: {ai.get('uncertainty') or 'Further clinical assessment required.'} "
                    f"· Recorded {format_timestamp(latest_ai['created_at'])}"
                )
            else:
                st.markdown(
                    "<div class='tf-subtle-note'>No advisory AI summary stored for this record yet. "
                    "Use <strong>Refresh AI Notes</strong> above to generate observations — triage rules remain active either way.</div>",
                    unsafe_allow_html=True,
                )

    # Doctor assignment + Staff Override
    st.markdown("<div class='tf-section-title'>Doctor Assignment & Staff Decisions</div>", unsafe_allow_html=True)
    d1, d2 = st.columns([1.0, 1.3], gap="large")

    with d1:
        with st.container(border=True):
            assigned_id = patient.get("assigned_doctor_id")
            if assigned_id:
                doc = next((d for d in doctors if d["doctor_id"] == assigned_id), None)
                st.markdown(f"**Assigned Doctor:** {doc['name'] if doc else assigned_id} ({assigned_id})")
                st.caption("Status: UNDER REVIEW")
                da, db = st.columns(2)
                with da:
                    if st.button("Complete Review", type="primary", use_container_width=True):
                        complete_doctor_review(assigned_id, actor=actor)
                        st.rerun()
                with db:
                    if st.button("Release Doctor", use_container_width=True):
                        release_doctor_assignment(assigned_id, actor=actor, reason="Released from Patient Details.")
                        st.rerun()
            elif patient["current_review_status"] == PRIORITY_REVIEWED:
                st.caption("Patient review is completed. No active doctor assigned.")
            elif available_docs:
                sel_doc = st.selectbox(
                    "Assign Available Doctor",
                    options=[d["doctor_id"] for d in available_docs],
                    format_func=lambda did: next(
                        (f"{d['name']} ({d['specialty']})" for d in available_docs if d["doctor_id"] == did),
                        did,
                    ),
                )
                if st.button("Assign Doctor", type="primary", use_container_width=True):
                    res = assign_patient_to_doctor(sel_doc, chosen, actor=actor)
                    if res["ok"]:
                        st.success(f"Assigned {chosen} to {sel_doc}.")
                        st.rerun()
                    else:
                        st.error(res["error"])
            else:
                st.caption("All 4 doctors are currently BUSY. Patient remains waiting in the queue.")

            st.markdown("<hr style='margin:10px 0;border:none;border-top:1px solid #EEF2F6;'>", unsafe_allow_html=True)
            st.markdown(f"**Priority:** {patient['current_review_priority']}")
            st.markdown(f"**Staff Override:** {'Yes — ' + str(patient.get('staff_assigned_priority')) if patient['staff_override'] else 'No'}")
            if patient.get("override_reason"):
                st.caption(f"Reason: {patient['override_reason']} ({patient.get('override_actor')})")

    with d2:
        with st.container(border=True):
            with st.form(f"override_form_{chosen}"):
                st.markdown("**Manual Priority Override** *(takes precedence over AI & rules)*")
                new_priority = st.selectbox("New Review Priority", options=REVIEW_PRIORITIES + [PRIORITY_REVIEWED])
                override_actor = st.text_input("Staff Identifier", value=actor)
                override_reason = st.text_area(
                    "Reason for Override (Required)",
                    placeholder="Document reason for changing queue priority...",
                    height=75,
                )
                if st.form_submit_button("Apply Staff Override", type="primary"):
                    res = override_patient_priority(
                        patient_id=chosen,
                        new_priority=new_priority,
                        reason=override_reason,
                        actor=override_actor,
                    )
                    if res["ok"]:
                        st.success(f"Priority overridden to **{new_priority}**.")
                        st.rerun()
                    else:
                        st.error(res["error"])

    # Histories in clean tabs
    tab_vitals, tab_assess, tab_override = st.tabs(
        ["Vital History", "Assessment Snapshots", "Audit History"]
    )
    with tab_vitals:
        history = get_vital_history(chosen)
        if history:
            for item in history:
                with st.container(border=True):
                    st.markdown(f"**{format_timestamp(item['created_at'])}** · {item.get('actor') or 'Staff'}")
                    if item.get("notes"):
                        st.caption(item["notes"])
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
