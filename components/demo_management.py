"""Demo Data Management component with add, edit, delete, dataset switching, and safe demo-only reset."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from patient_service import (
    clear_all_data,
    clear_demo_only,
    delete_patient,
    get_dashboard_metrics,
    get_queue_patients,
    register_patient,
    update_demo_patient,
)
from utils.formatting import format_time_only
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
        "Manage synthetic hackathon datasets safely. Demo patients are labeled `is_demo`, "
        "and demo-only resets preserve non-demo records and permanent Settings."
    )

    metrics = get_dashboard_metrics()
    flash = st.session_state.pop("demo_flash", None)
    if flash:
        st.success(flash)

    all_patients = get_queue_patients()
    demo_patients = [p for p in all_patients if p.get("is_demo")]
    non_demo_count = len(all_patients) - len(demo_patients)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Demo Patients", len(demo_patients))
    c2.metric("Non-Demo Patients", non_demo_count)
    c3.metric("Arrivals (Latest 60 min)", metrics["arrivals_in_hour"])
    c4.metric("Surge Status", "Active" if metrics["surge_active"] else "Normal")

    actor = st.session_state.get("staff_actor", "Demo Staff")

    # 1. Switch / Load Datasets
    st.markdown("<div class='tf-section-title'>Load Synthetic Datasets</div>", unsafe_allow_html=True)
    with st.container(border=True):
        ds_keys = list(DEMO_DATASETS.keys())
        selected_ds = st.selectbox(
            "Choose a Synthetic Dataset",
            options=ds_keys,
            format_func=lambda k: f"{DEMO_DATASETS[k]['name']} ({DEMO_DATASETS[k]['count']} patients)",
        )
        meta = DEMO_DATASETS[selected_ds]
        st.caption(meta["description"])

        d1, d2, d3 = st.columns(3)
        with d1:
            if st.button("Append Dataset", type="primary", use_container_width=True):
                res = load_named_dataset(selected_ds, replace_existing=False, actor=actor)
                if res["loaded"] > 0:
                    st.session_state["demo_flash"] = (
                        f"Loaded {res['loaded']} patient(s) from '{meta['name']}' ({res['skipped']} duplicates skipped)."
                    )
                else:
                    st.session_state["demo_flash"] = f"All patients from '{meta['name']}' are already loaded."
                st.rerun()
        with d2:
            if st.button("Replace Demo Only", use_container_width=True):
                cleared = clear_demo_only(actor=actor)
                res = load_named_dataset(selected_ds, replace_existing=False, actor=actor)
                st.session_state.pop("selected_patient_id", None)
                st.session_state["demo_flash"] = (
                    f"Replaced {cleared} demo record(s) with {res['loaded']} patient(s) from '{meta['name']}'. Non-demo records preserved."
                )
                st.rerun()
        with d3:
            if st.button("Replace Entire Queue", use_container_width=True):
                res = load_named_dataset(selected_ds, replace_existing=True, actor=actor)
                st.session_state.pop("selected_patient_id", None)
                st.session_state.pop("last_emergency_patient", None)
                st.session_state["demo_flash"] = (
                    f"Cleared {res['cleared']} record(s) and loaded {res['loaded']} patient(s) from '{meta['name']}'."
                )
                st.rerun()

    # 2. Clean Demo Patient Table
    st.markdown("<div class='tf-section-title'>Demo Patient Records</div>", unsafe_allow_html=True)
    if demo_patients:
        df_demo = pd.DataFrame(
            [
                {
                    "ID": p["patient_id"],
                    "Name": p.get("name_or_identifier") or "—",
                    "Age": p["age"] if p["age"] is not None else "—",
                    "Complaint": p.get("complaint") or "(Missing)",
                    "Status": p["workflow_status"],
                    "Priority": p["current_review_status"],
                    "Arrived": format_time_only(p["arrival_time"]),
                    "Doctor": p.get("assigned_doctor_id") or "—",
                }
                for p in demo_patients
            ]
        )
        st.dataframe(df_demo, use_container_width=True, hide_index=True, height=280)
    else:
        st.markdown("<div class='tf-empty'>No demo patient records loaded.</div>", unsafe_allow_html=True)

    # 3. Add / Edit / Delete Demo Records
    tab_add, tab_edit, tab_del = st.tabs(["Add Demo Patient", "Edit Demo Patient", "Delete Record"])

    with tab_add:
        with st.form("add_demo_form", clear_on_submit=True):
            a1, a2, a3 = st.columns([2, 1, 2])
            with a1:
                new_name = st.text_input("Identifier / Name", placeholder="Synthetic Demo Walk-In")
            with a2:
                new_age = st.text_input("Age", placeholder="42")
            with a3:
                new_complaint = st.text_input("Primary Complaint", placeholder="Moderate cough and fever")
            v1, v2, v3 = st.columns(3)
            with v1:
                new_hr = st.text_input("Heart Rate (bpm)", placeholder="94")
            with v2:
                new_bp = st.text_input("BP (SYS/DIA)", placeholder="126/82")
            with v3:
                new_spo2 = st.text_input("SpO2 (%)", placeholder="96")
            if st.form_submit_button("Add Synthetic Patient", type="primary"):
                res = register_patient(
                    {
                        "name_or_identifier": new_name or "Synthetic Demo Patient",
                        "age": new_age,
                        "complaint": new_complaint,
                        "heart_rate": new_hr,
                        "blood_pressure": new_bp,
                        "spo2": new_spo2,
                    },
                    actor=actor,
                    run_ai=False,
                    is_demo=True,
                )
                if res["ok"]:
                    st.session_state["demo_flash"] = f"Added synthetic demo patient **{res['patient']['patient_id']}**."
                    st.rerun()
                else:
                    for e in res["errors"]:
                        st.error(e)

    with tab_edit:
        if demo_patients:
            edit_pid = st.selectbox(
                "Select Demo Patient to Edit",
                options=[p["patient_id"] for p in demo_patients],
                format_func=lambda pid: next(
                    (f"{p['patient_id']} — {p.get('name_or_identifier')} ({p.get('complaint') or 'No complaint'})"
                     for p in demo_patients if p["patient_id"] == pid),
                    pid,
                ),
            )
            ep = next(p for p in demo_patients if p["patient_id"] == edit_pid)
            with st.form(f"edit_demo_{edit_pid}"):
                e_complaint = st.text_input("Primary Complaint", value=ep.get("complaint") or "")
                e1, e2, e3 = st.columns(3)
                with e1:
                    e_hr = st.text_input("Heart Rate (bpm)", value="" if ep.get("heart_rate") is None else str(int(ep["heart_rate"]) if float(ep["heart_rate"]).is_integer() else ep["heart_rate"]))
                with e2:
                    e_bp = st.text_input("BP (SYS/DIA)", value=ep.get("blood_pressure") or "")
                with e3:
                    e_spo2 = st.text_input("SpO2 (%)", value="" if ep.get("spo2") is None else str(int(ep["spo2"]) if float(ep["spo2"]).is_integer() else ep["spo2"]))
                if st.form_submit_button("Save Demo Edits", type="primary"):
                    res = update_demo_patient(
                        edit_pid,
                        {"complaint": e_complaint, "heart_rate": e_hr, "blood_pressure": e_bp, "spo2": e_spo2},
                        actor=actor,
                    )
                    if res["ok"]:
                        st.session_state["demo_flash"] = f"Updated **{edit_pid}** and refreshed queue priority."
                        st.rerun()
                    else:
                        for e in res["errors"]:
                            st.error(e)
        else:
            st.caption("No demo patients available to edit.")

    with tab_del:
        if all_patients:
            del_c1, del_c2 = st.columns([3.5, 1.3])
            with del_c1:
                target_pid = st.selectbox(
                    "Select Record to Delete",
                    options=[p["patient_id"] for p in all_patients],
                    format_func=lambda pid: next(
                        (f"{p['patient_id']} — {p.get('name_or_identifier')} ({'Demo' if p.get('is_demo') else 'Manual'})"
                         for p in all_patients if p["patient_id"] == pid),
                        pid,
                    ),
                )
            with del_c2:
                st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
                if st.button("Delete Selected", use_container_width=True):
                    pt = next((p for p in all_patients if p["patient_id"] == target_pid), None)
                    _confirm_delete_one(target_pid, (pt.get("name_or_identifier") if pt else "") or "Unnamed", actor)
        else:
            st.caption("No patient records currently in SQLite.")

    # 4. Reset Controls
    st.markdown("<div class='tf-section-title'>Reset & Cleanup</div>", unsafe_allow_html=True)
    r1, r2, r3 = st.columns(3)
    with r1:
        with st.container(border=True):
            st.markdown("**Reset Demo Only**")
            st.caption("Clears demo patients & frees their doctors. Preserves non-demo patients & Settings.")
            if st.button("Reset Demo Only", use_container_width=True):
                st.session_state["confirm_demo_only"] = True
    with r2:
        with st.container(border=True):
            st.markdown("**Reset & Reload 40 Demo**")
            st.caption("Clears all patient records and reloads a fresh 40-patient scenario.")
            if st.button("Reset Scenario", use_container_width=True):
                st.session_state["confirm_reset_demo"] = True
    with r3:
        with st.container(border=True):
            st.markdown("**Clear All Records**")
            st.caption("Removes all patient records and frees all 4 doctors. Settings remain.")
            if st.button("Clear All Data", use_container_width=True):
                st.session_state["confirm_clear_demo"] = True

    if st.session_state.get("confirm_demo_only"):
        with st.container(border=True):
            st.markdown("Confirm clearing **only demo records** (`is_demo = 1`)? Non-demo patients and Settings remain untouched.")
            a, b, _ = st.columns([1.4, 1.2, 3])
            with a:
                if st.button("Yes, Clear Demo Only", type="primary", use_container_width=True):
                    cleared = clear_demo_only(actor=actor)
                    st.session_state["confirm_demo_only"] = False
                    st.session_state.pop("selected_patient_id", None)
                    st.session_state["demo_flash"] = f"Cleared {cleared} demo record(s); non-demo records and Settings preserved."
                    st.rerun()
            with b:
                if st.button("Cancel", key="cancel_do", use_container_width=True):
                    st.session_state["confirm_demo_only"] = False
                    st.rerun()

    if st.session_state.get("confirm_reset_demo"):
        with st.container(border=True):
            st.markdown("Confirm resetting **all patient records** and reloading 40 fresh synthetic demo patients?")
            a, b, _ = st.columns([1.4, 1.2, 3])
            with a:
                if st.button("Yes, Reset Scenario", type="primary", use_container_width=True):
                    res = reset_demo_scenario(actor=actor)
                    st.session_state["confirm_reset_demo"] = False
                    st.session_state.pop("selected_patient_id", None)
                    st.session_state.pop("last_emergency_patient", None)
                    st.session_state["demo_flash"] = f"Cleared {res['cleared']} record(s) and reloaded {res['loaded']} demo patients."
                    st.rerun()
            with b:
                if st.button("Cancel Reset", use_container_width=True):
                    st.session_state["confirm_reset_demo"] = False
                    st.rerun()

    if st.session_state.get("confirm_clear_demo"):
        with st.container(border=True):
            st.markdown("Confirm removing **all patient records** from SQLite? Permanent Settings and audit log remain.")
            a, b, _ = st.columns([1.4, 1.2, 3])
            with a:
                if st.button("Yes, Clear All Data", type="primary", use_container_width=True):
                    cleared = clear_all_data(actor=actor)
                    st.session_state["confirm_clear_demo"] = False
                    st.session_state.pop("selected_patient_id", None)
                    st.session_state.pop("last_emergency_patient", None)
                    st.session_state["demo_flash"] = f"Cleared {cleared} patient record(s) and freed all doctors."
                    st.rerun()
            with b:
                if st.button("Cancel Clear", use_container_width=True):
                    st.session_state["confirm_clear_demo"] = False
                    st.rerun()
