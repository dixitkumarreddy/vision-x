"""Demo Data Management component for the 'Forty Patients, One Hour' scenario."""

from __future__ import annotations

import streamlit as st

from patient_service import clear_all_data, delete_patient, get_dashboard_metrics, get_queue_patients
from utils.sample_data import DEMO_DATASETS, load_demo_patients, load_named_dataset, reset_demo_scenario


@st.dialog("Confirm Delete Record")
def _confirm_delete_one(patient_id: str, label: str, actor: str) -> None:
    st.error(f"Permanently delete **{patient_id}** ({label}) and its history from SQLite?")
    reason = st.text_input("Reason (optional)", value="Deleted from Demo Data Management")
    c1, c2 = st.columns(2)
    with c1:
        if st.button("Yes, Delete Record", type="primary", use_container_width=True):
            res = delete_patient(patient_id, actor=actor, reason=reason)
            if res["ok"]:
                if st.session_state.get("selected_patient_id") == patient_id:
                    st.session_state.pop("selected_patient_id", None)
                if st.session_state.get("last_emergency_patient") == patient_id:
                    st.session_state.pop("last_emergency_patient", None)
                st.session_state["demo_flash"] = f"Deleted patient record **{patient_id}**."
                st.rerun()
            else:
                st.error(res["error"])
    with c2:
        if st.button("Cancel", use_container_width=True):
            st.rerun()


def render_demo_management(navigate) -> None:
    st.markdown("## Demo Data Management")
    st.caption(
        "Load, switch, clear, or delete individual records from synthetic hackathon datasets. "
        "All generated records are 100% fictional and labeled as synthetic demo data."
    )

    metrics = get_dashboard_metrics()
    flash = st.session_state.pop("demo_flash", None)
    if flash:
        st.success(flash)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Current Patients in DB", metrics["total_patients"])
    c2.metric("Arrivals (Latest 60 min)", metrics["arrivals_in_hour"])
    c3.metric("Surge Threshold", f"{metrics['surge_threshold']}/hr")
    c4.metric("Surge Status", "ACTIVE" if metrics["surge_active"] else "Normal")

    actor = st.session_state.get("staff_actor", "Demo Staff")

    st.markdown("#### Switch or Load Other Synthetic Datasets")
    ds_keys = list(DEMO_DATASETS.keys())
    selected_ds = st.selectbox(
        "Choose a Synthetic Dataset",
        options=ds_keys,
        format_func=lambda k: f"{DEMO_DATASETS[k]['name']} ({DEMO_DATASETS[k]['count']} patients)",
    )
    meta = DEMO_DATASETS[selected_ds]
    st.caption(meta["description"])

    d1, d2, _ = st.columns([1.6, 1.8, 2.2])
    with d1:
        if st.button("Append Dataset to Queue", type="primary", use_container_width=True):
            res = load_named_dataset(selected_ds, replace_existing=False, actor=actor)
            if res["loaded"] > 0:
                st.session_state["demo_flash"] = (
                    f"Loaded {res['loaded']} patient(s) from '{meta['name']}' ({res['skipped']} already existed)."
                )
            else:
                st.session_state["demo_flash"] = f"All patients from '{meta['name']}' are already loaded."
            st.rerun()
    with d2:
        if st.button("Replace Queue with Dataset", use_container_width=True):
            res = load_named_dataset(selected_ds, replace_existing=True, actor=actor)
            st.session_state.pop("selected_patient_id", None)
            st.session_state.pop("last_emergency_patient", None)
            st.session_state["demo_flash"] = (
                f"Replaced {res['cleared']} record(s) with {res['loaded']} patient(s) from '{meta['name']}'."
            )
            st.rerun()

    st.divider()

    st.markdown("#### Delete a Specific Patient Record")
    all_patients = get_queue_patients()
    if all_patients:
        del_col1, del_col2 = st.columns([3.5, 1.3])
        with del_col1:
            target_pid = st.selectbox(
                "Select Patient to Delete",
                options=[p["patient_id"] for p in all_patients],
                format_func=lambda pid: next(
                    (f"{p['patient_id']} — {p.get('name_or_identifier')} ({p.get('complaint') or 'No complaint'}) [{p['current_review_status']}]"
                     for p in all_patients if p["patient_id"] == pid),
                    pid,
                ),
            )
        with del_col2:
            st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
            if st.button("Delete Selected", use_container_width=True):
                pt = next((p for p in all_patients if p["patient_id"] == target_pid), None)
                _confirm_delete_one(
                    target_pid,
                    (pt.get("name_or_identifier") if pt else "") or "Unnamed",
                    actor,
                )
    else:
        st.caption("No patient records currently in SQLite.")

    st.divider()

    st.info(
        "Loading demo data runs the deterministic triage rules immediately so the queue is populated fast "
        "(and you can run Gemini AI analysis on any patient from Patient Details)."
    )

    col1, col2, col3 = st.columns(3)
    with col1:
        with st.container(border=True):
            st.markdown("#### Load 40 Demo Patients")
            st.caption("Adds any missing synthetic demo patients (`P-001` to `P-040`) into SQLite.")
            if st.button("Load 40 Demo Patients", use_container_width=True):
                res = load_demo_patients(actor=actor)
                if res["loaded"] > 0:
                    st.session_state["demo_flash"] = f"Loaded {res['loaded']} synthetic demo patients ({res['skipped']} already existed)."
                else:
                    st.session_state["demo_flash"] = "All 40 synthetic demo patients are already present."
                st.rerun()

    with col2:
        with st.container(border=True):
            st.markdown("#### Reset Demo Scenario")
            st.caption("Clears current patient records and reloads a fresh 40-patient hour.")
            if st.button("Reset Demo Scenario", use_container_width=True):
                st.session_state["confirm_reset_demo"] = True

    with col3:
        with st.container(border=True):
            st.markdown("#### Clear Demo Data")
            st.caption("Removes all patient records from SQLite (audit log records the clear event).")
            if st.button("Clear Demo Data", use_container_width=True):
                st.session_state["confirm_clear_demo"] = True

    if st.session_state.get("confirm_reset_demo"):
        with st.container(border=True):
            st.warning("Confirm Reset: This will delete all current patient records, assessments, and vital history, then reload 40 fresh synthetic demo patients.")
            a, b, _ = st.columns([1.4, 1.2, 3])
            with a:
                if st.button("Yes, Reset Scenario", type="primary", use_container_width=True):
                    res = reset_demo_scenario(actor=actor)
                    st.session_state["confirm_reset_demo"] = False
                    st.session_state.pop("selected_patient_id", None)
                    st.session_state.pop("last_emergency_patient", None)
                    st.session_state["demo_flash"] = f"Reset complete: cleared {res['cleared']} record(s) and reloaded {res['loaded']} demo patients."
                    st.rerun()
            with b:
                if st.button("Cancel Reset", use_container_width=True):
                    st.session_state["confirm_reset_demo"] = False
                    st.rerun()

    if st.session_state.get("confirm_clear_demo"):
        with st.container(border=True):
            st.error("Confirm Clear: This will permanently remove all current patient records, assessments, and vital history from SQLite.")
            a, b, _ = st.columns([1.4, 1.2, 3])
            with a:
                if st.button("Yes, Clear All Data", type="primary", use_container_width=True):
                    cleared = clear_all_data(actor=actor)
                    st.session_state["confirm_clear_demo"] = False
                    st.session_state.pop("selected_patient_id", None)
                    st.session_state.pop("last_emergency_patient", None)
                    st.session_state["demo_flash"] = f"Cleared {cleared} patient record(s) and associated data from SQLite."
                    st.rerun()
            with b:
                if st.button("Cancel Clear", use_container_width=True):
                    st.session_state["confirm_clear_demo"] = False
                    st.rerun()

    st.divider()
    if st.button("Open Live Triage Queue", use_container_width=False):
        navigate("Live Triage Queue")
