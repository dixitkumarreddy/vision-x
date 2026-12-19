"""Persistent Settings & simulated triage policy reference page."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from audit_service import log_event
from config import (
    EVENT_SETTINGS_UPDATED,
    GEMINI_MODEL,
    SURGE_THRESHOLD_PER_HOUR,
    VITAL_THRESHOLDS,
)
from database import get_setting, set_setting
from gemini_service import is_gemini_configured


def render_settings() -> None:
    st.markdown("## Settings")
    st.caption(
        "Configure persistent operational preferences for CarePriority. "
        "Settings are stored in SQLite and preserved across demo resets and restarts."
    )

    current_surge = int(get_setting("surge_threshold_per_hour", str(SURGE_THRESHOLD_PER_HOUR)) or SURGE_THRESHOLD_PER_HOUR)
    current_realistic = get_setting("realistic_queue_ordering", "true") == "true"
    current_auto_assign = get_setting("auto_assign_doctors", "false") == "true"

    with st.container(border=True):
        st.markdown("#### Operational Preferences")
        with st.form("settings_form"):
            surge_val = st.number_input(
                "Emergency Surge Threshold (patients arriving per 60 minutes)",
                min_value=5,
                max_value=200,
                value=max(5, current_surge),
                step=5,
            )
            realistic_val = st.checkbox(
                "Enable realistic dynamic queue ordering within equal non-emergency tiers",
                value=current_realistic,
                help="Never moves EMERGENCY or Immediate patients downward; uses deterministic wait/risk factors inside routine tiers.",
            )
            auto_assign_val = st.checkbox(
                "Prefer automatic doctor assignment indicator on Dashboard",
                value=current_auto_assign,
            )
            saved = st.form_submit_button("Save Settings", type="primary")

        if saved:
            set_setting("surge_threshold_per_hour", str(int(surge_val)))
            set_setting("realistic_queue_ordering", "true" if realistic_val else "false")
            set_setting("auto_assign_doctors", "true" if auto_assign_val else "false")
            log_event(
                event_type=EVENT_SETTINGS_UPDATED,
                actor=st.session_state.get("staff_actor", "Staff User"),
                patient_id=None,
                previous_value=f"surge={current_surge}, realistic={current_realistic}",
                new_value=f"surge={int(surge_val)}, realistic={realistic_val}",
                reason="Updated persistent operational settings.",
            )
            st.success("Settings saved to SQLite.")

    st.markdown("<div class='tf-section-title'>AI Integration Status</div>", unsafe_allow_html=True)
    with st.container(border=True):
        status_text = "Configured and ready" if is_gemini_configured() else "API key not configured"
        st.markdown(
            f"**Gemini Model:** `{GEMINI_MODEL}`  \n"
            f"**Credential Status:** {status_text} *(loaded securely from `.env` or Streamlit secrets; never displayed)*  \n"
            f"**Fallback Policy:** Deterministic rule engine remains fully active if Gemini is unavailable or rate-limited."
        )

    st.markdown("<div class='tf-section-title'>Simulated Triage Thresholds (Reference)</div>", unsafe_allow_html=True)
    st.caption("Prototype rules only — not clinically validated protocols.")
    rows = []
    for key, cfg in VITAL_THRESHOLDS.items():
        imm_parts = []
        urg_parts = []
        if "immediate_low" in cfg:
            imm_parts.append(f"< {cfg['immediate_low']} {cfg['unit']}")
        if "immediate_high" in cfg:
            imm_parts.append(f"≥ {cfg['immediate_high']} {cfg['unit']}")
        if "urgent_low" in cfg:
            urg_parts.append(f"< {cfg['urgent_low']} {cfg['unit']}")
        if "urgent_high" in cfg:
            urg_parts.append(f"≥ {cfg['urgent_high']} {cfg['unit']}")
        rows.append(
            {
                "Parameter": cfg["label"],
                "Immediate Review Trigger": " or ".join(imm_parts) or "—",
                "Urgent Review Trigger": " or ".join(urg_parts) or "—",
            }
        )
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
