"""Dynamic live triage queue component with operational statuses and doctor assignment."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from config import DOCTOR_AVAILABLE, REVIEW_PRIORITIES, REVIEW_STATUSES, WORKFLOW_STATUSES
from doctor_service import assign_patient_to_doctor, get_doctors
from patient_service import delete_patient, get_queue_patients, mark_patient_reviewed
from utils.formatting import ai_status_label, format_time_only, format_timestamp, priority_badge_html, status_pill_html


@st.dialog("Confirm Delete Patient")
def _confirm_queue_delete(patient_id: str, name: str, actor: str) -> None:
    st.error(
        f"Permanently delete **{patient_id}** ({name}) and its associated vital history and assessments?"
    )
    reason = st.text_input("Reason (optional)", value="Removed by staff from Live Triage Queue")
    c1, c2 = st.columns(2)
    with c1:
        if st.button("Yes, Delete", type="primary", use_container_width=True):
            res = delete_patient(patient_id, actor=actor, reason=reason)
            if res["ok"]:
                if st.session_state.get("selected_patient_id") == patient_id:
                    st.session_state.pop("selected_patient_id", None)
                if st.session_state.get("last_emergency_patient") == patient_id:
                    st.session_state.pop("last_emergency_patient", None)
                st.session_state["queue_flash"] = f"Deleted patient **{patient_id}**."
                st.rerun()
            else:
                st.error(res["error"])
    with c2:
        if st.button("Cancel", use_container_width=True):
            st.rerun()


def render_patient_queue(navigate) -> None:
    st.markdown("## Live Triage Queue")
    st.caption(
        "Backend-ordered dynamic queue. Emergency cases remain pinned at the top; "
        "position reasons explain every priority, reassessment, and assignment change."
    )

    flash = st.session_state.pop("queue_flash", None)
    if flash:
        st.success(flash)
    err_flash = st.session_state.pop("queue_error", None)
    if err_flash:
        st.error(err_flash)

    with st.container(border=True):
        f1, f2, f3, f4 = st.columns([1.1, 1.8, 1.4, 1.4])
        with f1:
            search_id = st.text_input("Patient ID", placeholder="P-001")
        with f2:
            search_complaint = st.text_input("Complaint / Symptom", placeholder="chest pain, fever...")
        with f3:
            workflow_filter = st.selectbox("Workflow Status", ["All"] + WORKFLOW_STATUSES)
        with f4:
            sort_by = st.selectbox("Sort By", ["Priority", "Arrival Time (Oldest)", "Arrival Time (Newest)"])

        f5, f6, f7 = st.columns([1.5, 1.5, 1.5])
        with f5:
            priority_filter = st.selectbox("Review Priority", ["All"] + REVIEW_PRIORITIES)
        with f6:
            status_filter = st.selectbox("Review Status", ["All"] + REVIEW_STATUSES)
        with f7:
            warning_filter = st.selectbox(
                "Risk / Data Filter",
                ["All", "Review Required", "With Warning Flags", "Missing Info", "Staff Overridden", "Needs Reassessment"],
            )

    patients = get_queue_patients(
        search_id=search_id,
        search_complaint=search_complaint,
        priority_filter=priority_filter,
        status_filter=status_filter,
        workflow_filter=workflow_filter,
        warning_filter=warning_filter,
        sort_by=sort_by,
    )

    available_docs = [d for d in get_doctors() if d["availability_status"] == DOCTOR_AVAILABLE]

    st.markdown(
        f"**{len(patients)} patient(s)** · {len(available_docs)} doctor(s) currently available"
    )
    if not patients:
        st.markdown("<div class='tf-empty'>No patients match the selected filters.</div>", unsafe_allow_html=True)
        return

    df_rows = []
    for pos, p in enumerate(patients, start=1):
        df_rows.append(
            {
                "#": pos,
                "ID": p["patient_id"],
                "Workflow": p["workflow_status"],
                "Age": p["age"] if p["age"] is not None else "—",
                "Arrived": format_time_only(p["arrival_time"]),
                "Complaint": p.get("complaint") or "(Missing)",
                "Priority": p["current_review_status"],
                "Doctor": p.get("assigned_doctor_id") or "—",
                "Missing": len(p["missing_information"]),
                "Updated": format_time_only(p.get("queue_updated_at") or p.get("updated_at")),
                "AI": ai_status_label(p.get("ai_status")),
            }
        )
    st.dataframe(pd.DataFrame(df_rows), use_container_width=True, hide_index=True)

    st.markdown("<div class='tf-section-title'>Patient Queue Controls</div>", unsafe_allow_html=True)
    page_size = 12
    total_pages = max(1, (len(patients) + page_size - 1) // page_size)
    page = (
        st.number_input("Page", min_value=1, max_value=total_pages, value=1, step=1)
        if total_pages > 1
        else 1
    )

    start = (page - 1) * page_size
    slice_patients = patients[start : start + page_size]
    actor = st.session_state.get("staff_actor", "Triage Nurse")

    for p in slice_patients:
        pid = p["patient_id"]
        with st.container(border=True):
            left, mid, right = st.columns([3.3, 2.0, 2.5])
            with left:
                tags = []
                if p.get("is_demo"):
                    tags.append("Demo")
                if p.get("needs_reassessment"):
                    tags.append("Reassessment Alert")
                if p.get("staff_override"):
                    tags.append("Override")
                meta_suffix = (" · " + " · ".join(tags)) if tags else ""
                st.markdown(
                    f"<div style='font-size:0.98rem;font-weight:700;color:#0F2942;'>"
                    f"{pid} — {p.get('name_or_identifier') or 'Unnamed'}"
                    f"<span style='font-size:0.78rem;font-weight:500;color:#64748B;'> · Age {p['age'] if p['age'] is not None else 'Missing'}{meta_suffix}</span></div>"
                    f"<div style='font-size:0.88rem;color:#334155;margin-top:2px;'>{p.get('complaint') or 'Primary complaint missing'}</div>"
                    f"<div style='font-size:0.79rem;color:#64748B;margin-top:4px;'>"
                    f"{p.get('queue_position_reason') or 'Ordered by priority and arrival time.'} "
                    f"· Updated {format_timestamp(p.get('queue_updated_at') or p.get('updated_at'))}</div>",
                    unsafe_allow_html=True,
                )
            with mid:
                st.markdown(
                    status_pill_html(p["workflow_status"])
                    + "<div style='height:5px;'></div>"
                    + priority_badge_html(p["current_review_status"]),
                    unsafe_allow_html=True,
                )
                if p.get("assigned_doctor_id"):
                    st.caption(f"Assigned: {p['assigned_doctor_id']}")
                elif p["missing_information"]:
                    st.caption(f"{len(p['missing_information'])} missing field(s)")
            with right:
                b1, b2, b3, b4 = st.columns(4)
                with b1:
                    if st.button("View", key=f"q_det_{pid}", use_container_width=True):
                        st.session_state["selected_patient_id"] = pid
                        navigate("Patient Details")
                with b2:
                    if st.button("Update", key=f"q_rea_{pid}", help="Reassess / update vitals", use_container_width=True):
                        st.session_state["selected_patient_id"] = pid
                        navigate("Patient Reassessment")
                with b3:
                    if st.button(
                        "Done",
                        key=f"q_rev_{pid}",
                        help="Mark REVIEW COMPLETED",
                        disabled=(p["current_review_status"] == "Reviewed"),
                        use_container_width=True,
                    ):
                        mark_patient_reviewed(pid, actor=actor, notes="Marked reviewed from live triage queue.")
                        st.session_state["queue_flash"] = f"{pid} marked REVIEW COMPLETED."
                        st.rerun()
                with b4:
                    if st.button("Del", key=f"q_del_{pid}", help="Delete this record", use_container_width=True):
                        _confirm_queue_delete(pid, p.get("name_or_identifier") or "Unnamed", actor)

                # Inline quick doctor assign when unassigned and doctor available
                if (
                    available_docs
                    and not p.get("assigned_doctor_id")
                    and p["current_review_status"] != "Reviewed"
                ):
                    nxt_doc = available_docs[0]
                    if st.button(
                        f"Assign → {nxt_doc['name']}",
                        key=f"q_doc_{pid}",
                        use_container_width=True,
                    ):
                        res = assign_patient_to_doctor(nxt_doc["doctor_id"], pid, actor=actor)
                        if res["ok"]:
                            st.session_state["queue_flash"] = f"Assigned {pid} to {nxt_doc['name']}."
                        else:
                            st.session_state["queue_error"] = res["error"]
                        st.rerun()
