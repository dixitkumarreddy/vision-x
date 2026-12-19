"""Healthcare Web Patient Portal–inspired dashboard for CarePriority.

Uses soft pastel blue, mint green, indigo, and restrained rose accents
with generous whitespace and live SQLite-backed metrics, trends, and doctor status.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import streamlit as st

from audit_service import get_audit_logs
from config import DOCTOR_AVAILABLE, PRIORITY_EMERGENCY, PRIORITY_REVIEWED
from doctor_service import get_doctors
from patient_service import clear_all_data, clear_demo_only, get_dashboard_metrics, get_queue_patients
from utils.formatting import format_time_only, format_timestamp, status_pill_html
from utils.sample_data import load_demo_patients, reset_demo_scenario


@st.dialog("Confirm Reset Demo Data")
def _confirm_reset_dialog(actor: str) -> None:
    st.markdown(
        "Choose a reset scope. Permanent application **Settings** are always preserved."
    )
    c1, c2, c3 = st.columns(3)
    with c1:
        if st.button("Reset Demo Only", type="primary", use_container_width=True):
            cleared = clear_demo_only(actor=actor)
            res = load_demo_patients(actor=actor)
            st.session_state.pop("selected_patient_id", None)
            st.session_state["dashboard_flash"] = (
                f"Cleared {cleared} demo record(s) and reloaded {res['loaded']} fresh demo patients. Non-demo patients preserved."
            )
            st.rerun()
    with c2:
        if st.button("Reset All & Reload 40", use_container_width=True):
            res = reset_demo_scenario(actor=actor)
            st.session_state.pop("selected_patient_id", None)
            st.session_state.pop("last_emergency_patient", None)
            st.session_state["dashboard_flash"] = (
                f"Cleared {res['cleared']} record(s) and reloaded {res['loaded']} synthetic demo patients."
            )
            st.rerun()
    with c3:
        if st.button("Clear All Records", use_container_width=True):
            cleared = clear_all_data(actor=actor)
            st.session_state.pop("selected_patient_id", None)
            st.session_state.pop("last_emergency_patient", None)
            st.session_state["dashboard_flash"] = (
                f"Cleared {cleared} patient record(s) and freed all doctor assignments."
            )
            st.rerun()


def _pastel_kpi_html(variant: str, label: str, icon: str, value: str | int, sub: str) -> str:
    return (
        f"<div class='portal-kpi portal-kpi-{variant}'>"
        f"<div class='portal-kpi-label'><span>{label}</span>"
        f"<span class='portal-kpi-icon'>{icon}</span></div>"
        f"<div class='portal-kpi-value'>{value}</div>"
        f"<div class='portal-kpi-sub'>{sub}</div>"
        f"</div>"
    )


def _greeting() -> str:
    hour = datetime.now(timezone.utc).astimezone().hour
    if hour < 12:
        return "Good morning"
    if hour < 17:
        return "Good afternoon"
    return "Good evening"


def _build_arrival_trend_df(patients: list[dict]) -> pd.DataFrame:
    buckets: dict[str, int] = {}
    for p in patients:
        raw_ts = p.get("arrival_time")
        if not raw_ts:
            continue
        try:
            dt = datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00"))
            # Group into calm 10-minute buckets
            minute_bucket = (dt.minute // 10) * 10
            label = dt.replace(minute=minute_bucket, second=0, microsecond=0).strftime("%H:%M")
            buckets[label] = buckets.get(label, 0) + 1
        except ValueError:
            continue
    if not buckets:
        return pd.DataFrame()
    ordered = sorted(buckets.items(), key=lambda kv: kv[0])
    return pd.DataFrame([{"Window": k, "Arrivals": v} for k, v in ordered]).set_index("Window")


def render_dashboard(navigate) -> None:
    metrics = get_dashboard_metrics()
    patients = get_queue_patients()
    doctors = get_doctors()
    actor = st.session_state.get("staff_actor", "Demo Staff")

    # Portal header with warm greeting & concise primary actions
    h_left, h_right = st.columns([3.0, 2.2])
    with h_left:
        st.markdown(f"## {_greeting()}, {actor}")
        st.caption(
            f"CarePriority · {metrics['arrivals_in_hour']} arrival(s) in latest 60 min "
            f"(surge threshold {metrics['surge_threshold']}/hr)"
            + (f" · {metrics['paused_count']} paused assessment(s)" if metrics.get("paused_count") else "")
        )
    with h_right:
        st.markdown("<div style='height:14px;'></div>", unsafe_allow_html=True)
        a1, a2, a3 = st.columns(3)
        with a1:
            if st.button("Emergency", type="primary", use_container_width=True):
                navigate("Emergency Registration")
        with a2:
            if st.button("Register", use_container_width=True):
                navigate("Register Patient")
        with a3:
            if st.button("Doctors", use_container_width=True):
                navigate("Doctor Management")

    flash = st.session_state.pop("dashboard_flash", None)
    if flash:
        st.success(flash)

    # Calm operational status banner
    if metrics["surge_active"]:
        st.markdown(
            f"<div style='background:#FFF1F2;border:1px solid #FECDD3;border-left:4px solid #E11D48;"
            f"border-radius:14px;padding:10px 16px;margin:6px 0 14px 0;font-size:0.89rem;color:#881337;'>"
            f"<strong>High Arrival Surge</strong> — {metrics['arrivals_in_hour']} arrivals in the latest 60 minutes "
            f"(threshold {metrics['surge_threshold']}/hr). {metrics['waiting_count']} waiting · "
            f"{metrics['available_doctors']}/{metrics['total_doctors']} doctors available."
            f"</div>",
            unsafe_allow_html=True,
        )
    elif metrics["total_patients"] > 0:
        st.markdown(
            f"<div style='background:#EBF8F4;border:1px solid #CBEAE0;border-left:4px solid #0D9488;"
            f"border-radius:14px;padding:9px 16px;margin:6px 0 14px 0;font-size:0.88rem;color:#115E59;'>"
            f"<strong>Smooth Operations</strong> — {metrics['arrivals_in_hour']} arrival(s) in latest 60 min · "
            f"{metrics['available_doctors']}/{metrics['total_doctors']} doctors ready for assignment."
            f"</div>",
            unsafe_allow_html=True,
        )

    # Active EMERGENCY cases strip (always kept immediately visible above everything else)
    emergency_patients = [p for p in patients if p["current_review_status"] == PRIORITY_EMERGENCY]
    if emergency_patients:
        st.markdown(
            f"<div style='font-size:0.78rem;font-weight:700;color:#BE123C;letter-spacing:0.04em;margin:4px 0 6px 0;'>"
            f"ACTIVE EMERGENCY CASES ({len(emergency_patients)}) — PINNED AT TOP OF QUEUE</div>",
            unsafe_allow_html=True,
        )
        for ep in emergency_patients:
            with st.container(border=True):
                ea, eb, ec = st.columns([3.8, 1.5, 1.0])
                with ea:
                    st.markdown(
                        f"**{ep['patient_id']} — {ep.get('name_or_identifier')}** · {ep.get('complaint') or 'Emergency'}"
                    )
                    st.caption(
                        f"Age: {ep['age'] if ep['age'] is not None else 'Not recorded'} · "
                        f"Arrived: {format_time_only(ep['arrival_time'])}"
                        + (f" · Doctor: {ep['assigned_doctor_id']}" if ep.get("assigned_doctor_id") else "")
                    )
                with eb:
                    st.markdown(status_pill_html(PRIORITY_EMERGENCY), unsafe_allow_html=True)
                with ec:
                    if st.button("Open", key=f"dash_em_{ep['patient_id']}", use_container_width=True):
                        st.session_state["selected_patient_id"] = ep["patient_id"]
                        navigate("Patient Details")

    # 4 Soft Pastel Portal KPI Tiles (blue, mint, indigo, rose)
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        st.markdown(
            _pastel_kpi_html(
                "blue",
                "Total Patients",
                "👥",
                metrics["total_patients"],
                f"{metrics['waiting_count']} waiting in queue",
            ),
            unsafe_allow_html=True,
        )
    with k2:
        st.markdown(
            _pastel_kpi_html(
                "mint",
                "Completed Reviews",
                "✓",
                metrics["reviewed"],
                f"{metrics['available_doctors']}/{metrics['total_doctors']} doctors available",
            ),
            unsafe_allow_html=True,
        )
    with k3:
        st.markdown(
            _pastel_kpi_html(
                "indigo",
                "Under Review",
                "🩺",
                metrics["under_review"],
                f"{metrics['busy_doctors']} doctor(s) currently busy",
            ),
            unsafe_allow_html=True,
        )
    with k4:
        st.markdown(
            _pastel_kpi_html(
                "rose",
                "Emergency Cases",
                "🚨",
                metrics["emergency_count"],
                f"{metrics['review_required_count']} review required",
            ),
            unsafe_allow_html=True,
        )

    if metrics["ai_failed"] > 0:
        st.markdown(
            f"<div class='tf-subtle-note'>{metrics['ai_failed']} record(s) have unavailable AI observations. "
            "Rule-based prioritization remains active — retry anytime inside Patient Details.</div>",
            unsafe_allow_html=True,
        )

    # Main Portal Workspace: Left (Metrics & Queue) | Right (Doctors & Activity)
    main_col, rail_col = st.columns([1.62, 1.0], gap="large")

    with main_col:
        st.markdown("<div class='tf-section-title'>Patient Flow & Status Trends</div>", unsafe_allow_html=True)
        with st.container(border=True):
            tab_arr, tab_brk = st.tabs(["Arrival Trend (10-min window)", "Queue Breakdown"])
            with tab_arr:
                df_trend = _build_arrival_trend_df(patients)
                if not df_trend.empty:
                    st.area_chart(df_trend, color="#0E7490", height=235)
                else:
                    st.caption("Load a demo dataset or register patients to see arrival trends.")
            with tab_brk:
                if patients:
                    counts: dict[str, int] = {}
                    for p in patients:
                        wf = p.get("workflow_status") or "WAITING"
                        counts[wf] = counts.get(wf, 0) + 1
                    df_counts = pd.DataFrame(
                        [{"Status": k, "Patients": v} for k, v in counts.items()]
                    ).set_index("Status")
                    st.bar_chart(df_counts, color="#0D9488", height=235, horizontal=True)
                else:
                    st.caption("No patients registered yet.")

        st.markdown("<div class='tf-section-title'>Next Patients in Queue</div>", unsafe_allow_html=True)
        active_queue = [
            p for p in patients
            if p["current_review_status"] not in {PRIORITY_REVIEWED, PRIORITY_EMERGENCY}
        ][:6]
        if active_queue:
            with st.container(border=True):
                for idx, p in enumerate(active_queue):
                    pc1, pc2, pc3 = st.columns([3.2, 1.8, 0.9])
                    with pc1:
                        st.markdown(
                            f"<div style='font-weight:600;color:#0F2942;font-size:0.93rem;'>"
                            f"{p['patient_id']} · {p.get('complaint') or 'No complaint recorded'}</div>"
                            f"<div style='font-size:0.79rem;color:#627D98;'>"
                            f"Age {p['age'] if p['age'] is not None else '—'} · Arrived {format_time_only(p['arrival_time'])}"
                            + (f" · Assigned {p['assigned_doctor_id']}" if p.get("assigned_doctor_id") else "")
                            + "</div>",
                            unsafe_allow_html=True,
                        )
                    with pc2:
                        st.markdown(status_pill_html(p["workflow_status"]), unsafe_allow_html=True)
                    with pc3:
                        if st.button("View", key=f"dash_open_{p['patient_id']}", use_container_width=True):
                            st.session_state["selected_patient_id"] = p["patient_id"]
                            navigate("Patient Details")
                    if idx < len(active_queue) - 1:
                        st.markdown("<hr style='margin:8px 0;border:none;border-top:1px solid #EEF4F8;'>", unsafe_allow_html=True)
        else:
            st.markdown("<div class='tf-empty'>No waiting patients in the queue right now.</div>", unsafe_allow_html=True)

    with rail_col:
        st.markdown("<div class='tf-section-title'>Doctor Roster</div>", unsafe_allow_html=True)
        with st.container(border=True):
            for idx, doc in enumerate(doctors):
                is_busy = doc["availability_status"] != DOCTOR_AVAILABLE
                dot_color = "#F59E0B" if is_busy else "#10B981"
                dc1, dc2 = st.columns([2.2, 1.2])
                with dc1:
                    sub = (
                        f"Reviewing <strong>{doc['current_patient_id']}</strong> · since {format_time_only(doc.get('review_start_time'))}"
                        if is_busy and doc.get("current_patient_id")
                        else f"{doc['specialty']} · {int(doc.get('reviews_completed') or 0)} done"
                    )
                    st.markdown(
                        f"<div style='font-weight:600;color:#0F2942;font-size:0.9rem;'>"
                        f"<span style='display:inline-block;width:8px;height:8px;border-radius:50%;"
                        f"background:{dot_color};margin-right:7px;'></span>{doc['name']}</div>"
                        f"<div style='font-size:0.77rem;color:#627D98;margin-left:15px;'>{sub}</div>",
                        unsafe_allow_html=True,
                    )
                with dc2:
                    st.markdown(
                        "<div style='text-align:right;margin-top:2px;'>"
                        + status_pill_html(doc["availability_status"])
                        + "</div>",
                        unsafe_allow_html=True,
                    )
                if idx < len(doctors) - 1:
                    st.markdown("<hr style='margin:9px 0;border:none;border-top:1px solid #EEF4F8;'>", unsafe_allow_html=True)

        st.markdown("<div class='tf-section-title'>Recent Updates</div>", unsafe_allow_html=True)
        with st.container(border=True):
            recent_logs = get_audit_logs(limit=6)
            if recent_logs:
                for idx, r in enumerate(recent_logs):
                    pid = r["patient_id"] or "SYSTEM"
                    ev = str(r["event_type"]).replace("_", " ").title()
                    st.markdown(
                        f"<div style='display:flex;justify-content:space-between;align-items:baseline;gap:8px;'>"
                        f"<div style='font-size:0.84rem;color:#0F2942;font-weight:600;'>{pid} · {ev}</div>"
                        f"<div style='font-size:0.73rem;color:#627D98;white-space:nowrap;'>{format_time_only(r['timestamp'])}</div>"
                        f"</div>"
                        f"<div style='font-size:0.75rem;color:#627D98;'>By {r['actor']}</div>",
                        unsafe_allow_html=True,
                    )
                    if idx < len(recent_logs) - 1:
                        st.markdown("<hr style='margin:7px 0;border:none;border-top:1px solid #EEF4F8;'>", unsafe_allow_html=True)
            else:
                st.caption("No activity recorded yet.")

    # Calm utility action bar
    st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)
    u1, u2, u3, u4, u5 = st.columns(5)
    with u1:
        if st.button("Live Triage Queue", use_container_width=True):
            navigate("Live Triage Queue")
    with u2:
        if st.button("Review Required", use_container_width=True):
            navigate("Review Required")
    with u3:
        if st.button("Reassessment", use_container_width=True):
            navigate("Patient Reassessment")
    with u4:
        if st.button("Load 40 Demo", use_container_width=True):
            res = load_demo_patients(actor=actor)
            st.session_state["dashboard_flash"] = (
                f"Loaded {res['loaded']} synthetic demo patients." if res["loaded"] > 0
                else "All 40 demo patients are already loaded."
            )
            st.rerun()
    with u5:
        if st.button("Reset Demo", use_container_width=True):
            _confirm_reset_dialog(actor)
