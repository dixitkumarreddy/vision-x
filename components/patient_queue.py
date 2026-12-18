"""Interactive live triage queue component."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from config import REVIEW_PRIORITIES, REVIEW_STATUSES
from patient_service import delete_patient, get_queue_patients, mark_patient_reviewed
from utils.formatting import ai_status_label, format_time_only, format_timestamp, priority_badge_html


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
        "Ordered dynamically from SQLite by review priority rank (respecting staff overrides) "
        "and arrival time. Queue updates persist across page refreshes and restarts."
    )

    flash = st.session_state.pop("queue_flash", None)
    if flash:
        st.success(flash)

    with st.container(border=True):
        f1, f2, f3, f4, f5, f6 = st.columns([1.1, 1.5, 1.4, 1.4, 1.4, 1.3])
        with f1:
            search_id = st.text_input("Patient ID", placeholder="P-001")
        with f2:
            search_complaint = st.text_input("Complaint / Symptom", placeholder="chest pain...")
        with f3:
            priority_filter = st.selectbox("Review Priority", ["All"] + REVIEW_PRIORITIES)
        with f4:
            status_filter = st.selectbox("Review Status", ["All"] + REVIEW_STATUSES)
        with f5:
            warning_filter = st.selectbox(
                "Flags / Filter",
                ["All", "With Warning Flags", "Missing Info", "Staff Overridden", "Needs Reassessment"],
            )
        with f6:
            sort_by = st.selectbox("Sort By", ["Priority", "Arrival Time (Oldest)", "Arrival Time (Newest)"])

    patients = get_queue_patients(
        search_id=search_id,
        search_complaint=search_complaint,
        priority_filter=priority_filter,
        status_filter=status_filter,
        warning_filter=warning_filter,
        sort_by=sort_by,
    )

    st.markdown(f"**Showing {len(patients)} patient(s)**")
    if not patients:
        st.info("No patients match the selected filters.")
        return

    # Compact scannable table overview
    df_rows = []
    for p in patients:
        df_rows.append(
            {
                "ID": p["patient_id"],
                "Age": p["age"] if p["age"] is not None else "Missing",
                "Arrival": format_time_only(p["arrival_time"]),
                "Primary Complaint": p.get("complaint") or "— (Missing)",
                "Priority": p["current_review_priority"],
                "Status": p["current_review_status"],
                "Warnings": len(p["warning_flags"]),
                "Missing Fields": len(p["missing_information"]),
                "Override": p["staff_assigned_priority"] if p["staff_override"] else "—",
                "AI": ai_status_label(p.get("ai_status")),
                "Last Reassessed": format_timestamp(p.get("last_reassessment_at")),
            }
        )
    st.dataframe(pd.DataFrame(df_rows), use_container_width=True, hide_index=True)

    st.markdown("#### Quick Patient Actions")
    # Limit rendered interactive cards to avoid excessive DOM height, allow selecting any
    page_size = 15
    total_pages = max(1, (len(patients) + page_size - 1) // page_size)
    if total_pages > 1:
        page = st.number_input("Page", min_value=1, max_value=total_pages, value=1, step=1)
    else:
        page = 1

    start = (page - 1) * page_size
    slice_patients = patients[start : start + page_size]

    actor = st.session_state.get("staff_actor", "Triage Nurse")
    for p in slice_patients:
        pid = p["patient_id"]
        with st.container(border=True):
            left, mid, right = st.columns([3.1, 2.2, 2.3])
            with left:
                demo_tag = " · *[Demo]*" if p.get("is_demo") else ""
                em_tag = " · **🔴 EMERGENCY TOP PRIORITY**" if p.get("current_review_status") == "EMERGENCY" else ""
                reassess_tag = " · **NEEDS REASSESSMENT**" if p.get("needs_reassessment") else ""
                st.markdown(
                    f"**{pid}** ({p.get('name_or_identifier') or 'Unnamed'}) — Age: "
                    f"{p['age'] if p['age'] is not None else 'Missing'}{em_tag}{demo_tag}{reassess_tag}"
                )
                st.caption(
                    f"Complaint: {p.get('complaint') or 'Not recorded'} · "
                    f"Arrived: {format_timestamp(p['arrival_time'])} · "
                    f"Last Reassessed: {format_timestamp(p.get('last_reassessment_at'))}"
                )
            with mid:
                st.markdown(priority_badge_html(p["current_review_status"]), unsafe_allow_html=True)
                flags_summary = []
                if p["warning_flags"]:
                    flags_summary.append(f"{len(p['warning_flags'])} warning flag(s)")
                if p["missing_information"]:
                    flags_summary.append(f"{len(p['missing_information'])} missing")
                if p["staff_override"]:
                    flags_summary.append(f"Override: {p['staff_assigned_priority']}")
                st.caption(" · ".join(flags_summary) if flags_summary else "No flags recorded")
            with right:
                b1, b2, b3, b4 = st.columns(4)
                with b1:
                    if st.button("Details", key=f"q_det_{pid}", use_container_width=True):
                        st.session_state["selected_patient_id"] = pid
                        navigate("Patient Details")
                with b2:
                    if st.button("Reassess", key=f"q_rea_{pid}", use_container_width=True):
                        st.session_state["selected_patient_id"] = pid
                        navigate("Patient Reassessment")
                with b3:
                    if st.button(
                        "Done",
                        key=f"q_rev_{pid}",
                        help="Mark patient as Reviewed",
                        disabled=(p["current_review_status"] == "Reviewed"),
                        use_container_width=True,
                    ):
                        mark_patient_reviewed(pid, actor=actor, notes="Marked reviewed from live triage queue.")
                        st.success(f"{pid} marked as Reviewed.")
                        st.rerun()
                with b4:
                    if st.button(
                        "Delete",
                        key=f"q_del_{pid}",
                        help="Delete this patient record",
                        use_container_width=True,
                    ):
                        _confirm_queue_delete(pid, p.get("name_or_identifier") or "Unnamed", actor)
