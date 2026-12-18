"""Overview dashboard component for TriageFlow AI."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from audit_service import get_audit_logs, get_recent_overrides
from config import PRIORITY_EMERGENCY, PRIORITY_REVIEWED
from patient_service import clear_all_data, get_dashboard_metrics, get_queue_patients
from utils.formatting import format_time_only, format_timestamp, priority_badge_html
from utils.sample_data import load_demo_patients, reset_demo_scenario


@st.dialog("Confirm Reset Demo Data")
def _confirm_reset_dialog(actor: str) -> None:
    st.warning(
        "Choose how you want to reset SQLite data. All current patient records, "
        "assessments, and vital sign history will be cleared."
    )
    c1, c2 = st.columns(2)
    with c1:
        if st.button("Reset & Reload 40 Demo", type="primary", use_container_width=True):
            res = reset_demo_scenario(actor=actor)
            st.session_state.pop("selected_patient_id", None)
            st.session_state.pop("last_emergency_patient", None)
            st.session_state["dashboard_flash"] = (
                f"Reset complete: cleared {res['cleared']} record(s) and reloaded {res['loaded']} synthetic demo patients."
            )
            st.rerun()
    with c2:
        if st.button("Clear All Records Only", use_container_width=True):
            cleared = clear_all_data(actor=actor)
            st.session_state.pop("selected_patient_id", None)
            st.session_state.pop("last_emergency_patient", None)
            st.session_state["dashboard_flash"] = (
                f"Cleared {cleared} patient record(s) and associated data from SQLite."
            )
            st.rerun()


def render_dashboard(navigate) -> None:
    metrics = get_dashboard_metrics()
    patients = get_queue_patients()

    st.markdown("## Emergency Triage Overview")
    st.caption(
        "Live SQLite-backed workload snapshot for incoming casualty desk reviews. "
        "All priority categories are simulated workflow flags for staff review."
    )

    flash = st.session_state.pop("dashboard_flash", None)
    if flash:
        st.success(flash)

    # Prominent EMERGENCY patients section at the very top
    emergency_patients = [p for p in patients if p["current_review_status"] == PRIORITY_EMERGENCY]
    if emergency_patients:
        st.markdown(
            f"""
            <div style="background:#FEF2F2;border:2px solid #DC2626;border-radius:10px;
                        padding:12px 16px;margin-bottom:14px;">
              <div style="font-weight:800;color:#991B1B;font-size:1.0rem;letter-spacing:0.02em;">
                EMERGENCY PRIORITY QUEUE — {len(emergency_patients)} ACTIVE PATIENT(S) AT TOP OF QUEUE
              </div>
              <div style="color:#7F1D1D;font-size:0.84rem;margin-top:2px;">
                Pinned above all normal triage rules and AI outputs. Immediate staff attention required.
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        for ep in emergency_patients:
            with st.container(border=True):
                ea, eb, ec = st.columns([3.4, 1.5, 1.1])
                with ea:
                    st.markdown(
                        f"**{ep['patient_id']} — {ep.get('name_or_identifier')}** · "
                        f"{ep.get('complaint') or 'Emergency'}  \n"
                        f"<span style='color:#475569;font-size:0.83rem;'>"
                        f"Age: {ep['age'] if ep['age'] is not None else 'Not recorded'} · "
                        f"Arrived: {format_time_only(ep['arrival_time'])}"
                        f"{' · Notes: ' + ep['additional_notes'] if ep.get('additional_notes') else ''}"
                        f"</span>",
                        unsafe_allow_html=True,
                    )
                with eb:
                    st.markdown(priority_badge_html(PRIORITY_EMERGENCY), unsafe_allow_html=True)
                with ec:
                    if st.button("Open", key=f"dash_em_{ep['patient_id']}", use_container_width=True):
                        st.session_state["selected_patient_id"] = ep["patient_id"]
                        navigate("Patient Details")

    # Surge workload indicator
    if metrics["surge_active"]:
        st.markdown(
            f"""
            <div style="background:#FEF2F2;border:1px solid #EF4444;border-left:5px solid #DC2626;
                        border-radius:8px;padding:12px 16px;margin-bottom:16px;">
              <div style="font-weight:700;color:#991B1B;font-size:0.96rem;">
                HIGH ARRIVAL SURGE INDICATOR — {metrics['arrivals_in_hour']} arrivals in the latest 60-minute window
              </div>
              <div style="color:#7F1D1D;font-size:0.86rem;margin-top:2px;">
                Configured workload threshold ({metrics['surge_threshold']} patients/hour) exceeded.
                {metrics['awaiting_review']} awaiting clinical review · {metrics['immediate_count']} immediate flags.
                <em>Workload indicator only; staff retain operational judgment.</em>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    elif metrics["total_patients"] > 0:
        st.markdown(
            f"""
            <div style="background:#F0FDF4;border:1px solid #86EFAC;border-left:5px solid #16A34A;
                        border-radius:8px;padding:10px 16px;margin-bottom:16px;">
              <span style="font-weight:600;color:#166534;">
                NORMAL WORKLOAD — {metrics['arrivals_in_hour']} arrival(s) in the latest 60-minute window
              </span>
              <span style="color:#14532D;font-size:0.86rem;">
                (Surge threshold: {metrics['surge_threshold']} patients/hour)
              </span>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # KPI metrics row 1 (Emergency Patients prominently included)
    c0, c1, c2, c3, c4 = st.columns(5)
    c0.metric("Emergency Patients", metrics["emergency_count"])
    c1.metric("Total Registered", metrics["total_patients"])
    c2.metric("Awaiting Review", metrics["queue_size"])
    c3.metric("Immediate / Urgent", metrics["urgent_flagged"], help=f"{metrics['immediate_count']} Immediate")
    c4.metric("Reviewed", metrics["reviewed"])

    # KPI metrics row 2
    c5, c6, c7, c8 = st.columns(4)
    c5.metric("With Warning Flags", metrics["with_warning_flags"])
    c6.metric("Incomplete Intake", metrics["missing_info_count"])
    c7.metric("Needs Reassessment", metrics["needs_reassessment"])
    c8.metric("Staff Overrides", metrics["overridden"])

    if metrics["ai_failed"] > 0:
        st.warning(
            f"{metrics['ai_failed']} patient record(s) have unavailable AI analysis. "
            "Deterministic triage rules remain active; open Patient Details to retry Gemini analysis."
        )

    st.markdown("#### Quick Actions")
    qa_r1 = st.columns(4)
    with qa_r1[0]:
        if st.button("Emergency Registration", type="primary", use_container_width=True):
            navigate("Emergency Registration")
    with qa_r1[1]:
        if st.button("Register Patient", use_container_width=True):
            navigate("Register Patient")
    with qa_r1[2]:
        if st.button("Live Triage Queue", use_container_width=True):
            navigate("Live Triage Queue")
    with qa_r1[3]:
        if st.button("Patient Reassessment", use_container_width=True):
            navigate("Patient Reassessment")

    qa_r2 = st.columns(4)
    with qa_r2[0]:
        if st.button("Audit History", use_container_width=True):
            navigate("Audit History")
    with qa_r2[1]:
        if st.button("Load 40 Demo", use_container_width=True):
            res = load_demo_patients(actor=st.session_state.get("staff_actor", "Demo Staff"))
            if res["loaded"] > 0:
                st.session_state["dashboard_flash"] = f"Loaded {res['loaded']} synthetic demo patients."
            else:
                st.session_state["dashboard_flash"] = "All 40 demo patients are already loaded."
            st.rerun()
    with qa_r2[2]:
        if st.button("Reset Demo", use_container_width=True):
            _confirm_reset_dialog(st.session_state.get("staff_actor", "Demo Staff"))

    st.divider()

    # Priority distribution chart & top urgent patients
    left, right = st.columns([1.1, 1.4])

    with left:
        st.markdown("#### Queue Breakdown by Review Status")
        if patients:
            short_labels = {
                "EMERGENCY": "Emergency",
                "Immediate Clinical Review": "Immediate",
                "Urgent Clinical Review": "Urgent",
                "Awaiting Information": "Awaiting Info",
                "Standard Clinical Review": "Standard",
                "Reviewed": "Reviewed",
            }
            counts: dict[str, int] = {}
            for p in patients:
                status = short_labels.get(p["current_review_status"], p["current_review_status"])
                counts[status] = counts.get(status, 0) + 1
            df_counts = pd.DataFrame(
                [{"Review Status": k, "Patients": v} for k, v in counts.items()]
            ).set_index("Review Status")
            st.bar_chart(df_counts, color="#0F2942", height=270, horizontal=True)
        else:
            st.info("No patients registered yet. Click **Load 40 Demo** or **Register Patient** to begin.")

    with right:
        st.markdown("#### Top Priority Patients Awaiting Review")
        active_queue = [
            p
            for p in patients
            if p["current_review_status"] not in {PRIORITY_REVIEWED, PRIORITY_EMERGENCY}
        ][:6]
        if active_queue:
            for p in active_queue:
                with st.container(border=True):
                    top_a, top_c = st.columns([4.2, 1.2])
                    with top_a:
                        st.markdown(
                            f"**{p['patient_id']}** · {p.get('complaint') or 'No complaint recorded'}",
                        )
                        st.markdown(
                            priority_badge_html(p["current_review_status"]),
                            unsafe_allow_html=True,
                        )
                        st.caption(
                            f"Age: {p['age'] if p['age'] is not None else 'Missing'} · "
                            f"Arrived: {format_time_only(p['arrival_time'])} · "
                            f"Missing fields: {len(p['missing_information'])}"
                            + (" · Staff Override" if p["staff_override"] else "")
                        )
                    with top_c:
                        if st.button("Open", key=f"dash_open_{p['patient_id']}", use_container_width=True):
                            st.session_state["selected_patient_id"] = p["patient_id"]
                            navigate("Patient Details")
        else:
            st.info("No patients currently awaiting review.")

    st.divider()

    # Recent updates & recent staff overrides
    col_u, col_o = st.columns(2)
    with col_u:
        st.markdown("#### Recent Activity")
        recent_logs = get_audit_logs(limit=8)
        if recent_logs:
            df_recent = pd.DataFrame(
                [
                    {
                        "Time": format_timestamp(r["timestamp"]),
                        "Patient": r["patient_id"] or "SYSTEM",
                        "Event": r["event_type"],
                        "Actor": r["actor"],
                    }
                    for r in recent_logs
                ]
            )
            st.dataframe(df_recent, use_container_width=True, hide_index=True)
        else:
            st.caption("No activity recorded yet.")

    with col_o:
        st.markdown("#### Recent Staff Overrides")
        overrides = get_recent_overrides(limit=6)
        if overrides:
            df_ov = pd.DataFrame(
                [
                    {
                        "Time": format_timestamp(r["timestamp"]),
                        "Patient": r["patient_id"] or "—",
                        "From → To": f"{r['previous_value']} → {r['new_value']}",
                        "Reason": r["reason"] or "—",
                    }
                    for r in overrides
                ]
            )
            st.dataframe(df_ov, use_container_width=True, hide_index=True)
        else:
            st.caption("No staff overrides recorded yet.")
