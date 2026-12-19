"""Four-Doctor Management & Review Workflow console."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from config import DOCTOR_AVAILABLE, PRIORITY_EMERGENCY, PRIORITY_REVIEWED, WORKFLOW_PAUSED
from doctor_service import (
    assign_next_eligible_patient,
    assign_patient_to_doctor,
    auto_fill_available_doctors,
    complete_doctor_review,
    evaluate_reallocation_candidates,
    get_assignment_history,
    get_doctors,
    reallocate_doctor_for_emergency,
    release_doctor_assignment,
)
from patient_service import get_queue_patients
from utils.formatting import format_timestamp, priority_badge_html, status_pill_html


def render_doctor_management(navigate) -> None:
    actor = st.session_state.get("staff_actor", "Triage Coordinator")

    head_l, head_r = st.columns([3.4, 1.4])
    with head_l:
        st.markdown("## Doctor Management")
        st.caption(
            "Live four-doctor assignment board. Each doctor reviews one patient at a time; "
            "all availability and active reviews persist in SQLite."
        )
    with head_r:
        st.markdown("<div style='height:14px;'></div>", unsafe_allow_html=True)
        if st.button("Auto-Assign Available", type="primary", use_container_width=True):
            res = auto_fill_available_doctors(actor=actor)
            if res["assigned_count"] > 0:
                pairs = ", ".join(f"{d}→{p}" for d, p in res["assignments"])
                st.session_state["doc_flash"] = f"Assigned {res['assigned_count']} patient(s): {pairs}"
            else:
                st.session_state["doc_flash"] = "No available doctors or unassigned waiting patients right now."
            st.rerun()

    flash = st.session_state.pop("doc_flash", None)
    if flash:
        st.success(flash)
    err_flash = st.session_state.pop("doc_error", None)
    if err_flash:
        st.error(err_flash)

    doctors = get_doctors()
    available_count = sum(1 for d in doctors if d["availability_status"] == DOCTOR_AVAILABLE)
    busy_count = len(doctors) - available_count
    total_done = sum(int(d.get("reviews_completed") or 0) for d in doctors)

    all_patients = get_queue_patients()
    unassigned_eligible = [
        p for p in all_patients
        if p["current_review_status"] != PRIORITY_REVIEWED and not p.get("assigned_doctor_id")
    ]

    # Clean Orivia-style open KPI strip
    paused_patients = [p for p in all_patients if p.get("workflow_status") == WORKFLOW_PAUSED]
    unassigned_emergencies = [
        p for p in all_patients
        if (p.get("is_emergency") or p["current_review_status"] == PRIORITY_EMERGENCY)
        and not p.get("assigned_doctor_id")
        and p["current_review_status"] != PRIORITY_REVIEWED
    ]

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Available Doctors", available_count)
    k2.metric("Busy Reviewing", busy_count)
    k3.metric("Paused Assessments", len(paused_patients))
    k4.metric("Waiting Unassigned", len(unassigned_eligible))
    k5.metric("Reviews Completed", total_done)

    # Paused assessments ready to resume banner
    if paused_patients:
        st.markdown("<div class='tf-section-title'>Paused Assessments (Preserved & Ready to Resume)</div>", unsafe_allow_html=True)
        for pp in paused_patients:
            with st.container(border=True):
                pa, pb, pc = st.columns([3.4, 1.4, 1.4])
                with pa:
                    st.markdown(
                        f"**{pp['patient_id']} — {pp.get('name_or_identifier')}** · {pp.get('complaint') or 'No complaint'}"
                    )
                    st.caption(
                        f"Paused from {pp.get('paused_from_doctor_id') or 'doctor'} · "
                        f"{pp.get('pause_reason') or 'Emergency reallocation'}"
                    )
                with pb:
                    st.markdown(status_pill_html(WORKFLOW_PAUSED), unsafe_allow_html=True)
                with pc:
                    avail_docs = [d for d in doctors if d["availability_status"] == DOCTOR_AVAILABLE]
                    if avail_docs:
                        if st.button(f"Resume ({avail_docs[0]['doctor_id']})", key=f"res_{pp['patient_id']}", type="primary", use_container_width=True):
                            r = assign_patient_to_doctor(avail_docs[0]["doctor_id"], pp["patient_id"], actor=actor, notes="Resumed paused assessment.")
                            if r["ok"]:
                                st.session_state["doc_flash"] = f"Resumed paused patient {pp['patient_id']} with {avail_docs[0]['name']}."
                            else:
                                st.session_state["doc_error"] = r["error"]
                            st.rerun()
                    else:
                        st.caption("Waiting for free doctor")

    # Safe Emergency Reallocation panel when unassigned emergency exists and doctors are busy
    if unassigned_emergencies:
        realloc_state = evaluate_reallocation_candidates()
        st.markdown("<div class='tf-section-title'>Emergency Reallocation Controls</div>", unsafe_allow_html=True)
        with st.container(border=True):
            em_target = unassigned_emergencies[0]
            st.markdown(
                f"**Unassigned EMERGENCY:** `{em_target['patient_id']}` — {em_target.get('name_or_identifier')} "
                f"({em_target.get('complaint') or 'Emergency'})"
            )
            if realloc_state["safe_candidates"]:
                st.caption("Explicit safety check found lower-urgency stable assessment(s) that may be safely paused:")
                cand = realloc_state["safe_candidates"][0]
                if st.button(
                    f"Safely Pause {cand['current_patient_id']} & Reassign {cand['name']} to {em_target['patient_id']}",
                    type="primary",
                    use_container_width=True,
                ):
                    r = reallocate_doctor_for_emergency(
                        doctor_id=cand["doctor_id"],
                        emergency_patient_id=em_target["patient_id"],
                        actor=actor,
                        reason=cand["safety_reason"],
                    )
                    if r["ok"]:
                        st.session_state["doc_flash"] = (
                            f"Paused {r['paused_patient_id']} safely and reassigned {r['doctor_name']} to EMERGENCY {r['emergency_patient_id']}."
                        )
                    else:
                        st.session_state["doc_error"] = r["error"]
                    st.rerun()
            else:
                st.markdown(
                    "<div class='tf-subtle-note'><strong>Protected Active Assessments:</strong> "
                    "No ongoing assessment can be safely auto-interrupted (all busy doctors are reviewing critical, "
                    "urgent, or unverified REVIEW REQUIRED patients). Staff review required.</div>",
                    unsafe_allow_html=True,
                )
            for prot in realloc_state["protected"]:
                st.caption(f"Protected — {prot['name']} ({prot['current_patient_id']}): {prot['safety_reason']}")

    st.markdown("<div class='tf-section-title'>Active Roster (4 Doctors)</div>", unsafe_allow_html=True)

    # Clean 2x2 roster layout
    for row_start in range(0, len(doctors), 2):
        cols = st.columns(2, gap="large")
        for idx, doc in enumerate(doctors[row_start : row_start + 2]):
            with cols[idx]:
                did = doc["doctor_id"]
                is_busy = doc["availability_status"] != DOCTOR_AVAILABLE
                dot_color = "#EA580C" if is_busy else "#10B981"
                with st.container(border=True):
                    top_a, top_b = st.columns([3, 1.3])
                    with top_a:
                        st.markdown(
                            f"<div style='font-size:1.05rem;font-weight:700;color:#0F2942;'>"
                            f"<span style='display:inline-block;width:9px;height:9px;border-radius:50%;"
                            f"background:{dot_color};margin-right:8px;'></span>"
                            f"{doc['name']}</div>"
                            f"<div style='font-size:0.84rem;color:#64748B;margin-top:2px;'>"
                            f"{did} · {doc['specialty']} · {int(doc.get('reviews_completed') or 0)} completed</div>",
                            unsafe_allow_html=True,
                        )
                    with top_b:
                        st.markdown(
                            "<div style='text-align:right;margin-top:4px;'>"
                            + status_pill_html(doc["availability_status"])
                            + "</div>",
                            unsafe_allow_html=True,
                        )

                    st.markdown("<hr style='margin:12px 0;border:none;border-top:1px solid #EEF2F6;'>", unsafe_allow_html=True)

                    if is_busy and doc.get("current_patient_id"):
                        pid = doc["current_patient_id"]
                        st.markdown(
                            f"<div style='font-size:0.82rem;color:#64748B;'>Currently Reviewing</div>"
                            f"<div style='font-size:0.98rem;font-weight:600;color:#0F172A;margin:2px 0;'>"
                            f"{pid} — {doc.get('patient_name') or 'Unnamed'}</div>"
                            f"<div style='font-size:0.86rem;color:#475569;margin-bottom:6px;'>"
                            f"{doc.get('patient_complaint') or 'No complaint recorded'}</div>",
                            unsafe_allow_html=True,
                        )
                        st.markdown(
                            priority_badge_html(doc.get("patient_priority"))
                            + f" <span style='font-size:0.78rem;color:#64748B;margin-left:8px;'>Started: {format_timestamp(doc.get('review_start_time'))}</span>",
                            unsafe_allow_html=True,
                        )
                        st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)
                        b1, b2, b3 = st.columns(3)
                        with b1:
                            if st.button("Complete", key=f"doc_done_{did}", type="primary", use_container_width=True):
                                res = complete_doctor_review(did, actor=actor)
                                if res["ok"]:
                                    st.session_state["doc_flash"] = f"{doc['name']} completed review of {res['completed_patient_id']} and is now AVAILABLE."
                                else:
                                    st.session_state["doc_error"] = res["error"]
                                st.rerun()
                        with b2:
                            if st.button("Release", key=f"doc_rel_{did}", use_container_width=True):
                                res = release_doctor_assignment(did, actor=actor, reason="Released back to waiting queue.")
                                if res["ok"]:
                                    st.session_state["doc_flash"] = f"Released {res['released_patient_id']} back to queue ({res['restored_status']})."
                                else:
                                    st.session_state["doc_error"] = res["error"]
                                st.rerun()
                        with b3:
                            if st.button("Open", key=f"doc_open_{did}", use_container_width=True):
                                st.session_state["selected_patient_id"] = pid
                                navigate("Patient Details")
                    else:
                        st.markdown(
                            "<div style='font-size:0.88rem;color:#64748B;padding:8px 0 12px 0;'>"
                            "Ready for next patient assignment. "
                            f"Last status: <strong>{doc.get('review_completion_status') or 'Idle'}</strong>"
                            "</div>",
                            unsafe_allow_html=True,
                        )
                        if st.button("Assign Next Eligible Patient", key=f"doc_next_{did}", type="primary", use_container_width=True):
                            res = assign_next_eligible_patient(did, actor=actor)
                            if res["ok"]:
                                st.session_state["doc_flash"] = f"Assigned {res['patient_id']} to {doc['name']}."
                            else:
                                st.session_state["doc_error"] = res["error"]
                            st.rerun()

    st.markdown("<div class='tf-section-title'>Manual Assignment & Override</div>", unsafe_allow_html=True)
    if unassigned_eligible:
        with st.container(border=True):
            m1, m2, m3 = st.columns([1.8, 2.6, 1.3])
            with m1:
                doc_opts = [d["doctor_id"] for d in doctors]
                chosen_doc = st.selectbox(
                    "Doctor",
                    options=doc_opts,
                    format_func=lambda did: next(
                        (f"{d['name']} ({d['availability_status']})" for d in doctors if d["doctor_id"] == did),
                        did,
                    ),
                )
            with m2:
                pat_opts = [p["patient_id"] for p in unassigned_eligible]
                chosen_pat = st.selectbox(
                    "Eligible Patient",
                    options=pat_opts,
                    format_func=lambda pid: next(
                        (f"{p['patient_id']} — {p.get('complaint') or 'No complaint'} [{p['workflow_status']}]"
                         for p in unassigned_eligible if p["patient_id"] == pid),
                        pid,
                    ),
                )
            with m3:
                st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
                if st.button("Assign", use_container_width=True):
                    res = assign_patient_to_doctor(chosen_doc, chosen_pat, actor=actor, notes="Manual assignment by staff.")
                    if res["ok"]:
                        st.session_state["doc_flash"] = f"Manually assigned {chosen_pat} to {chosen_doc}."
                    else:
                        st.session_state["doc_error"] = res["error"]
                    st.rerun()
    else:
        st.caption("All active patients are currently assigned or completed.")

    st.markdown("<div class='tf-section-title'>Recent Assignment Activity</div>", unsafe_allow_html=True)
    history = get_assignment_history(limit=25)
    if history:
        df_h = pd.DataFrame(
            [
                {
                    "Doctor": f"{h.get('doctor_name') or h['doctor_id']} ({h['doctor_id']})",
                    "Patient": f"{h['patient_id']} — {h.get('patient_name') or ''}".strip(" —"),
                    "Status": h["status"],
                    "Assigned At": format_timestamp(h["assigned_at"]),
                    "Completed / Released": format_timestamp(h["completed_at"]),
                    "Notes": h.get("notes") or "—",
                }
                for h in history
            ]
        )
        st.dataframe(df_h, use_container_width=True, hide_index=True)
    else:
        st.caption("No doctor assignment history recorded yet.")
