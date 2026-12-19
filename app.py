"""CarePriority – Intelligent Emergency Patient Prioritization System (Streamlit Entry Point)."""

from __future__ import annotations

import streamlit as st

from components.audit_history import render_audit_history
from components.dashboard import render_dashboard
from components.demo_management import render_demo_management
from components.doctor_management import render_doctor_management
from components.emergency_registration import render_emergency_registration
from components.patient_details import render_patient_details
from components.patient_queue import render_patient_queue
from components.patient_registration import render_patient_registration
from components.reassessment import render_reassessment
from components.review_required import render_review_required
from components.settings import render_settings
from config import APP_FULL_TITLE, APP_NAME, APP_SUBTITLE, DISCLAIMER_TEXT, GEMINI_MODEL, HACKATHON_CONTEXT
from database import init_db
from gemini_service import is_gemini_configured

st.set_page_config(
    page_title=APP_FULL_TITLE,
    page_icon="🏥",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Initialize & safely migrate SQLite database on startup
init_db()

# Calm pastel blue & mint green Healthcare Web Portal design system
st.markdown(
    """
    <style>
      /* Hide Streamlit built-in Deploy button & unwanted toolbar/menu chrome */
      [data-testid="stAppDeployButton"],
      .stDeployButton,
      [data-testid="stToolbarActions"],
      #MainMenu,
      footer {
        display: none !important;
        visibility: hidden !important;
      }

      /* Canvas & typography */
      .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
        background-color: #F3F8FB !important;
        color: #0F2942 !important;
        font-size: 15px;
      }
      header[data-testid="stHeader"] {
        background-color: #F3F8FB !important;
      }
      .block-container {
        padding-top: 1.4rem !important;
        padding-bottom: 2.5rem !important;
        max-width: 1400px !important;
      }
      h1, h2, h3, h4, h5 {
        color: #0F2942 !important;
        letter-spacing: -0.02em;
      }
      h2 { font-size: 1.62rem !important; font-weight: 700 !important; margin-bottom: 0.2rem !important; }
      h4 { font-size: 1.02rem !important; font-weight: 600 !important; }
      label, [data-testid="stWidgetLabel"] p {
        color: #334E68 !important;
        font-weight: 500 !important;
        font-size: 0.89rem !important;
      }
      [data-testid="stMarkdownContainer"] p,
      [data-testid="stMarkdownContainer"] li {
        color: #1E3A52;
        font-size: 0.94rem;
        line-height: 1.5;
      }
      [data-testid="stCaptionContainer"] p {
        color: #627D98 !important;
        font-size: 0.84rem !important;
      }

      /* Section headings & portal utilities */
      .tf-section-title {
        font-size: 1.0rem;
        font-weight: 700;
        color: #0F2942;
        margin: 16px 0 10px 0;
        letter-spacing: -0.01em;
      }
      .tf-empty {
        background: #FFFFFF;
        border: 1px dashed #CBD5E1;
        border-radius: 16px;
        padding: 20px;
        color: #627D98;
        text-align: center;
        font-size: 0.92rem;
      }
      .tf-subtle-note {
        background: #EEF6FA;
        border-left: 3px solid #0E7490;
        border-radius: 10px;
        padding: 10px 14px;
        color: #1E3A52;
        font-size: 0.86rem;
        margin: 8px 0 14px 0;
      }
      .tf-ai-inline {
        background: #F4FAF8;
        border: 1px solid #CBEAE0;
        border-radius: 12px;
        padding: 12px 15px;
        color: #0F2942;
        font-size: 0.9rem;
        margin-top: 6px;
      }
      .tf-brand-bar {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding-bottom: 10px;
        margin-bottom: 10px;
        border-bottom: 1px solid #E1ECF2;
      }

      /* Pastel portal KPI tiles */
      .portal-kpi {
        border-radius: 18px;
        padding: 18px 20px;
        border: 1px solid rgba(15, 41, 66, 0.05);
        box-shadow: 0 2px 8px rgba(14, 116, 144, 0.04);
        margin-bottom: 10px;
      }
      .portal-kpi-blue { background: linear-gradient(135deg, #E8F4FD 0%, #F2F9FF 100%); }
      .portal-kpi-mint { background: linear-gradient(135deg, #E6F7F1 0%, #F2FBF8 100%); }
      .portal-kpi-indigo { background: linear-gradient(135deg, #ECEFFF 0%, #F5F7FF 100%); }
      .portal-kpi-rose { background: linear-gradient(135deg, #FEECEF 0%, #FFF5F6 100%); }
      .portal-kpi-label {
        font-size: 0.82rem;
        font-weight: 600;
        color: #486581;
        margin-bottom: 8px;
        display: flex;
        align-items: center;
        justify-content: space-between;
      }
      .portal-kpi-icon {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 30px;
        height: 30px;
        border-radius: 10px;
        background: rgba(255, 255, 255, 0.85);
        font-size: 0.95rem;
      }
      .portal-kpi-value {
        font-size: 1.9rem;
        font-weight: 800;
        color: #0F2942;
        line-height: 1.1;
        letter-spacing: -0.02em;
      }
      .portal-kpi-sub {
        font-size: 0.77rem;
        color: #627D98;
        margin-top: 6px;
      }

      /* Standard Streamlit metric cards */
      div[data-testid="stMetric"] {
        background-color: #FFFFFF !important;
        border: 1px solid #E1ECF2 !important;
        border-radius: 16px !important;
        padding: 13px 16px !important;
        box-shadow: 0 2px 6px rgba(15, 41, 66, 0.03) !important;
      }
      div[data-testid="stMetricLabel"] p {
        color: #627D98 !important;
        font-weight: 500 !important;
        font-size: 0.81rem !important;
      }
      div[data-testid="stMetricValue"] {
        color: #0F2942 !important;
        font-weight: 700 !important;
        font-size: 1.65rem !important;
      }

      /* Soft rounded white cards */
      div[data-testid="stVerticalBlockBorderWrapper"] {
        background-color: #FFFFFF !important;
        border: 1px solid #E1ECF2 !important;
        border-radius: 18px !important;
        box-shadow: 0 2px 8px rgba(14, 116, 144, 0.035) !important;
      }
      div[data-testid="stDataFrame"] {
        background-color: #FFFFFF !important;
        border: 1px solid #E1ECF2 !important;
        border-radius: 14px !important;
        overflow: hidden;
      }

      /* Buttons: calm teal-blue primary & crisp white secondary */
      [data-testid="stMain"] button[kind="secondary"],
      [data-testid="stMain"] [data-testid="stBaseButton-secondary"],
      [data-testid="stMain"] [data-testid="stBaseButton-secondaryFormSubmit"],
      [data-testid="stDialog"] button[kind="secondary"],
      [data-testid="stDialog"] [data-testid="stBaseButton-secondary"] {
        background-color: #FFFFFF !important;
        color: #0F2942 !important;
        border: 1px solid #CBDCE6 !important;
        border-radius: 12px !important;
        font-weight: 600 !important;
        font-size: 0.86rem !important;
        padding: 0.45rem 0.85rem !important;
      }
      [data-testid="stMain"] button[kind="secondary"] *,
      [data-testid="stMain"] [data-testid="stBaseButton-secondary"] *,
      [data-testid="stMain"] [data-testid="stBaseButton-secondaryFormSubmit"] *,
      [data-testid="stDialog"] button[kind="secondary"] *,
      [data-testid="stDialog"] [data-testid="stBaseButton-secondary"] * {
        color: #0F2942 !important;
      }
      [data-testid="stMain"] button[kind="secondary"]:hover,
      [data-testid="stMain"] [data-testid="stBaseButton-secondary"]:hover,
      [data-testid="stDialog"] button[kind="secondary"]:hover {
        background-color: #EAF4FA !important;
        border-color: #0E7490 !important;
      }
      [data-testid="stMain"] button[kind="secondary"]:disabled,
      [data-testid="stMain"] [data-testid="stBaseButton-secondary"]:disabled {
        background-color: #F4F8FB !important;
        border-color: #E1ECF2 !important;
      }
      [data-testid="stMain"] button[kind="secondary"]:disabled * {
        color: #94A3B8 !important;
      }

      [data-testid="stMain"] button[kind="primary"],
      [data-testid="stMain"] button[kind="primaryFormSubmit"],
      [data-testid="stMain"] [data-testid="stBaseButton-primary"],
      [data-testid="stMain"] [data-testid="stBaseButton-primaryFormSubmit"],
      [data-testid="stMain"] [data-testid="stFormSubmitButton"] button,
      [data-testid="stDialog"] button[kind="primary"],
      [data-testid="stDialog"] [data-testid="stBaseButton-primary"] {
        background-color: #0E7490 !important;
        color: #FFFFFF !important;
        border: 1px solid #0E7490 !important;
        border-radius: 12px !important;
        font-weight: 600 !important;
        font-size: 0.86rem !important;
      }
      [data-testid="stMain"] button[kind="primary"] *,
      [data-testid="stMain"] button[kind="primaryFormSubmit"] *,
      [data-testid="stMain"] [data-testid="stBaseButton-primary"] *,
      [data-testid="stMain"] [data-testid="stBaseButton-primaryFormSubmit"] *,
      [data-testid="stMain"] [data-testid="stFormSubmitButton"] button *,
      [data-testid="stDialog"] button[kind="primary"] *,
      [data-testid="stDialog"] [data-testid="stBaseButton-primary"] * {
        color: #FFFFFF !important;
      }
      [data-testid="stMain"] button[kind="primary"]:hover,
      [data-testid="stMain"] button[kind="primaryFormSubmit"]:hover,
      [data-testid="stMain"] [data-testid="stBaseButton-primary"]:hover,
      [data-testid="stMain"] [data-testid="stBaseButton-primaryFormSubmit"]:hover,
      [data-testid="stMain"] [data-testid="stFormSubmitButton"] button:hover,
      [data-testid="stDialog"] button[kind="primary"]:hover {
        background-color: #0C5F78 !important;
        border-color: #0C5F78 !important;
      }

      /* Inputs & selects */
      [data-testid="stMain"] input,
      [data-testid="stMain"] textarea,
      [data-testid="stMain"] [data-baseweb="select"] > div,
      [data-testid="stMain"] [data-baseweb="input"] > div {
        background-color: #FFFFFF !important;
        color: #0F2942 !important;
        border-color: #CBDCE6 !important;
        border-radius: 12px !important;
      }
      [data-testid="stMain"] input::placeholder,
      [data-testid="stMain"] textarea::placeholder {
        color: #8BA3B5 !important;
      }
      [data-testid="stMain"] [data-baseweb="select"] span,
      [data-testid="stMain"] [data-baseweb="select"] svg {
        color: #0F2942 !important;
        fill: #0F2942 !important;
      }

      div[data-testid="stAlert"] {
        border-radius: 12px !important;
        font-size: 0.9rem !important;
      }

      /* Calm white portal sidebar with pastel blue active highlight */
      section[data-testid="stSidebar"] {
        background-color: #FFFFFF !important;
        border-right: 1px solid #E1ECF2 !important;
      }
      section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
      section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] h3,
      section[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p,
      section[data-testid="stSidebar"] label,
      section[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p {
        color: #334E68 !important;
      }
      section[data-testid="stSidebar"] input,
      section[data-testid="stSidebar"] textarea {
        color: #0F2942 !important;
        background-color: #F3F8FB !important;
        border-color: #CBDCE6 !important;
        border-radius: 10px !important;
      }
      section[data-testid="stSidebar"] button {
        background-color: transparent !important;
        border: 1px solid transparent !important;
        border-radius: 12px !important;
        color: #334E68 !important;
        text-align: left !important;
        font-weight: 500 !important;
        padding: 0.45rem 0.75rem !important;
      }
      section[data-testid="stSidebar"] button p {
        color: #334E68 !important;
        font-size: 0.9rem !important;
      }
      section[data-testid="stSidebar"] button:hover {
        background-color: #EAF4FA !important;
        color: #0E7490 !important;
      }
      section[data-testid="stSidebar"] button:hover p {
        color: #0E7490 !important;
        font-weight: 600 !important;
      }
      section[data-testid="stSidebar"] button[kind="primary"] {
        background-color: #E6F4F8 !important;
        border: 1px solid #B6DCE7 !important;
      }
      section[data-testid="stSidebar"] button[kind="primary"] p {
        color: #0E7490 !important;
        font-weight: 700 !important;
      }

      /* Download button */
      [data-testid="stDownloadButton"] button {
        background-color: #FFFFFF !important;
        color: #0E7490 !important;
        border: 1px solid #0E7490 !important;
        border-radius: 12px !important;
        font-weight: 600 !important;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

NAV_PAGES = [
    ("Dashboard", "📊"),
    ("Register Patient", "📝"),
    ("Emergency Registration", "🚨"),
    ("Live Triage Queue", "🗂️"),
    ("Review Required", "🔎"),
    ("Doctor Management", "🩺"),
    ("Patient Reassessment", "🔄"),
    ("Audit History", "🧾"),
    ("Demo Data Management", "🧪"),
    ("Settings", "⚙️"),
]

if "current_page" not in st.session_state:
    st.session_state["current_page"] = "Dashboard"
if "staff_actor" not in st.session_state:
    st.session_state["staff_actor"] = "Triage Nurse (Demo)"


def navigate(page_name: str) -> None:
    st.session_state["current_page"] = page_name
    st.rerun()


# Sidebar Navigation (calm white healthcare portal style)
with st.sidebar:
    st.markdown(
        f"<div style='padding:6px 4px 10px 4px;'>"
        f"<div style='display:flex;align-items:center;gap:10px;'>"
        f"<div style='width:34px;height:34px;border-radius:10px;background:linear-gradient(135deg,#0E7490,#14B8A6);"
        f"color:#FFFFFF;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:1.0rem;'>+</div>"
        f"<div>"
        f"<div style='font-size:1.15rem;font-weight:800;color:#0F2942;letter-spacing:-0.02em;line-height:1.1;'>{APP_NAME}</div>"
        f"<div style='font-size:0.74rem;color:#627D98;'>{APP_SUBTITLE}</div>"
        f"</div></div></div>",
        unsafe_allow_html=True,
    )
    st.markdown("<hr style='margin:6px 0 12px 0;border:none;border-top:1px solid #E1ECF2;'>", unsafe_allow_html=True)

    for page_name, icon in NAV_PAGES:
        is_active = st.session_state["current_page"] == page_name
        label = f"{icon}  {page_name}"
        if st.button(
            label,
            key=f"nav_{page_name}",
            type="primary" if is_active else "secondary",
            use_container_width=True,
        ):
            navigate(page_name)

    st.markdown("<hr style='margin:14px 0;border:none;border-top:1px solid #E1ECF2;'>", unsafe_allow_html=True)
    st.session_state["staff_actor"] = st.text_input(
        "Active Staff / User",
        value=st.session_state["staff_actor"],
        help="Recorded in SQLite audit logs for registrations, assignments, and overrides.",
    )

    gemini_ok = is_gemini_configured()
    dot = "#10B981" if gemini_ok else "#94A3B8"
    st.markdown(
        f"<div style='background:#F3F8FB;border:1px solid #E1ECF2;border-radius:12px;padding:10px 12px;"
        f"font-size:0.76rem;color:#486581;margin-top:10px;line-height:1.55;'>"
        f"<span style='display:inline-block;width:7px;height:7px;border-radius:50%;background:{dot};margin-right:6px;'></span>"
        f"AI Service: <strong style='color:#0F2942;'>{'Ready' if gemini_ok else 'Offline'}</strong><br>"
        f"Model: <code style='color:#0E7490;background:#E6F4F8;padding:1px 5px;border-radius:4px;'>{GEMINI_MODEL}</code><br>"
        f"Storage: <strong style='color:#0F2942;'>SQLite</strong>"
        f"</div>",
        unsafe_allow_html=True,
    )

# Clean minimal top brand bar (no heavy dark banner clutter)
st.markdown(
    f"""
    <div class="tf-brand-bar">
      <div>
        <span style="font-size:0.84rem;color:#64748B;">{HACKATHON_CONTEXT}</span>
      </div>
      <div style="font-size:0.76rem;color:#475569;background:#FFFFFF;border:1px solid #E5EAF0;padding:4px 12px;border-radius:999px;font-weight:600;">
        Prototype · Human-in-the-Loop
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)
st.markdown(f"<div style='font-size:0.8rem;color:#64748B;margin:-4px 0 12px 0;'>{DISCLAIMER_TEXT}</div>", unsafe_allow_html=True)

# Page router
current_page = st.session_state["current_page"]
if current_page == "Dashboard":
    render_dashboard(navigate)
elif current_page == "Register Patient":
    render_patient_registration(navigate)
elif current_page == "Emergency Registration":
    render_emergency_registration(navigate)
elif current_page == "Live Triage Queue":
    render_patient_queue(navigate)
elif current_page == "Review Required":
    render_review_required(navigate)
elif current_page == "Doctor Management":
    render_doctor_management(navigate)
elif current_page == "Patient Details":
    render_patient_details(navigate)
elif current_page == "Patient Reassessment":
    render_reassessment(navigate)
elif current_page == "Audit History":
    render_audit_history()
elif current_page == "Demo Data Management":
    render_demo_management(navigate)
elif current_page == "Settings":
    render_settings()
else:
    render_dashboard(navigate)
