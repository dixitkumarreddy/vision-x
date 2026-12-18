"""TriageFlow AI — Emergency Triage Support Dashboard (Streamlit Entry Point)."""

from __future__ import annotations

import streamlit as st

from components.audit_history import render_audit_history
from components.dashboard import render_dashboard
from components.demo_management import render_demo_management
from components.emergency_registration import render_emergency_registration
from components.patient_details import render_patient_details
from components.patient_queue import render_patient_queue
from components.patient_registration import render_patient_registration
from components.reassessment import render_reassessment
from config import APP_NAME, APP_SUBTITLE, DISCLAIMER_TEXT, GEMINI_MODEL, HACKATHON_CONTEXT
from database import init_db
from gemini_service import is_gemini_configured

st.set_page_config(
    page_title=f"{APP_NAME} — {APP_SUBTITLE}",
    page_icon="🏥",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Initialize SQLite database on startup
init_db()

# Consistent light professional healthcare theme (navy blue, white, light grey, red for emergencies)
st.markdown(
    """
    <style>
      /* Main app surface & typography */
      .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
        background-color: #F4F7FA !important;
        color: #0F172A !important;
      }
      header[data-testid="stHeader"] {
        background-color: #F4F7FA !important;
      }
      /* Ensure labels, captions, and markdown text stay high-contrast navy/slate */
      label, [data-testid="stWidgetLabel"] p, [data-testid="stMarkdownContainer"] p,
      [data-testid="stMarkdownContainer"] li, h1, h2, h3, h4, h5 {
        color: #0F172A;
      }
      [data-testid="stCaptionContainer"] p {
        color: #475569 !important;
      }

      /* Main content & dialog buttons: eliminate unintended black backgrounds & invisible text */
      [data-testid="stMain"] button[kind="secondary"],
      [data-testid="stMain"] [data-testid="stBaseButton-secondary"],
      [data-testid="stMain"] [data-testid="stBaseButton-secondaryFormSubmit"],
      [data-testid="stDialog"] button[kind="secondary"],
      [data-testid="stDialog"] [data-testid="stBaseButton-secondary"] {
        background-color: #FFFFFF !important;
        color: #0F2942 !important;
        border: 1px solid #94A3B8 !important;
        font-weight: 600 !important;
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
        background-color: #E2E8F0 !important;
        border-color: #0F2942 !important;
      }
      [data-testid="stMain"] button[kind="secondary"]:disabled,
      [data-testid="stMain"] [data-testid="stBaseButton-secondary"]:disabled {
        background-color: #F1F5F9 !important;
        border-color: #CBD5E1 !important;
      }
      [data-testid="stMain"] button[kind="secondary"]:disabled * {
        color: #94A3B8 !important;
      }

      /* Primary & form submit buttons (including dialogs): crisp navy blue with white text */
      [data-testid="stMain"] button[kind="primary"],
      [data-testid="stMain"] button[kind="primaryFormSubmit"],
      [data-testid="stMain"] [data-testid="stBaseButton-primary"],
      [data-testid="stMain"] [data-testid="stBaseButton-primaryFormSubmit"],
      [data-testid="stMain"] [data-testid="stFormSubmitButton"] button,
      [data-testid="stDialog"] button[kind="primary"],
      [data-testid="stDialog"] [data-testid="stBaseButton-primary"] {
        background-color: #0F2942 !important;
        color: #FFFFFF !important;
        border: 1px solid #0F2942 !important;
        font-weight: 600 !important;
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
        background-color: #1E3A5F !important;
        border-color: #1E3A5F !important;
      }

      /* Inputs, textareas, selectboxes: always white background & dark text */
      [data-testid="stMain"] input,
      [data-testid="stMain"] textarea,
      [data-testid="stMain"] [data-baseweb="select"] > div,
      [data-testid="stMain"] [data-baseweb="input"] > div {
        background-color: #FFFFFF !important;
        color: #0F172A !important;
        border-color: #CBD5E1 !important;
      }
      [data-testid="stMain"] input::placeholder,
      [data-testid="stMain"] textarea::placeholder {
        color: #64748B !important;
      }
      [data-testid="stMain"] [data-baseweb="select"] span,
      [data-testid="stMain"] [data-baseweb="select"] svg {
        color: #0F172A !important;
        fill: #0F172A !important;
      }

      /* Download button */
      [data-testid="stDownloadButton"] button {
        background-color: #FFFFFF !important;
        color: #0F2942 !important;
        border: 1px solid #0F2942 !important;
        font-weight: 600 !important;
      }

      /* Sidebar styling: clean dark navy with high-contrast white text */
      section[data-testid="stSidebar"] {
        background-color: #0F2942 !important;
        color: #F8FAFC !important;
      }
      section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
      section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] h3,
      section[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p,
      section[data-testid="stSidebar"] label,
      section[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p {
        color: #F1F5F9 !important;
      }
      section[data-testid="stSidebar"] input,
      section[data-testid="stSidebar"] textarea {
        color: #0F172A !important;
        background-color: #FFFFFF !important;
        border-color: #94A3B8 !important;
      }
      section[data-testid="stSidebar"] button {
        background-color: #1E3A5F !important;
        border: 1px solid #335C85 !important;
        color: #F8FAFC !important;
        text-align: left !important;
        font-weight: 500 !important;
      }
      section[data-testid="stSidebar"] button p {
        color: #F8FAFC !important;
      }
      section[data-testid="stSidebar"] button:hover {
        background-color: #2563EB !important;
        border-color: #60A5FA !important;
        color: #FFFFFF !important;
      }

      /* Cards, metrics, and topbar */
      div[data-testid="stMetric"] {
        background-color: #FFFFFF !important;
        border: 1px solid #CBD5E1 !important;
        border-radius: 10px !important;
        padding: 12px 16px !important;
        box-shadow: 0 1px 2px rgba(15, 41, 66, 0.05);
      }
      div[data-testid="stMetricLabel"] p {
        color: #475569 !important;
        font-weight: 600 !important;
      }
      div[data-testid="stMetricValue"] {
        color: #0F2942 !important;
        font-weight: 700 !important;
      }
      div[data-testid="stVerticalBlockBorderWrapper"] {
        background-color: #FFFFFF !important;
        border-radius: 10px !important;
      }
      div[data-testid="stDataFrame"] {
        background-color: #FFFFFF !important;
        border-radius: 8px;
      }
      .triage-topbar {
        background: #0F2942;
        color: #FFFFFF;
        padding: 14px 20px;
        border-radius: 10px;
        margin-bottom: 14px;
        display: flex;
        justify-content: space-between;
        align-items: center;
      }
      .triage-disclaimer {
        background: #EFF6FF;
        border: 1px solid #BFDBFE;
        color: #1E3A8A;
        padding: 8px 14px;
        border-radius: 8px;
        font-size: 0.83rem;
        margin-bottom: 14px;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

NAV_PAGES = [
    "Dashboard",
    "Register Patient",
    "Emergency Registration",
    "Live Triage Queue",
    "Patient Reassessment",
    "Audit History",
    "Demo Data Management",
]

if "current_page" not in st.session_state:
    st.session_state["current_page"] = "Dashboard"
if "staff_actor" not in st.session_state:
    st.session_state["staff_actor"] = "Triage Nurse (Demo)"


def navigate(page_name: str) -> None:
    st.session_state["current_page"] = page_name
    st.rerun()


# Sidebar Navigation
with st.sidebar:
    st.markdown(f"### {APP_NAME}")
    st.caption(APP_SUBTITLE)
    st.divider()

    for page in NAV_PAGES:
        is_active = st.session_state["current_page"] == page
        label = f"▸ {page}" if is_active else page
        if st.button(label, key=f"nav_{page}", use_container_width=True):
            navigate(page)

    st.divider()
    st.session_state["staff_actor"] = st.text_input(
        "Active Staff / Demo User",
        value=st.session_state["staff_actor"],
        help="Recorded in the SQLite audit log for registrations, reassessments, and overrides.",
    )

    st.divider()
    gemini_ok = is_gemini_configured()
    st.markdown(
        f"**Gemini API:** {'Configured' if gemini_ok else 'Missing Key'}  \n"
        f"**Model:** `{GEMINI_MODEL}`  \n"
        f"**Storage:** SQLite (persistent)"
    )

# Top banner & safety disclaimer
st.markdown(
    f"""
    <div class="triage-topbar">
      <div>
        <div style="font-size:1.3rem;font-weight:700;letter-spacing:-0.01em;">{APP_NAME}</div>
        <div style="font-size:0.84rem;color:#CBD5E1;">{HACKATHON_CONTEXT}</div>
      </div>
      <div style="font-size:0.8rem;background:#1E3A5F;padding:6px 12px;border-radius:999px;border:1px solid #3B82F6;">
        Prototype · Human-in-the-Loop
      </div>
    </div>
    <div class="triage-disclaimer">{DISCLAIMER_TEXT}</div>
    """,
    unsafe_allow_html=True,
)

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
elif current_page == "Patient Details":
    render_patient_details(navigate)
elif current_page == "Patient Reassessment":
    render_reassessment(navigate)
elif current_page == "Audit History":
    render_audit_history()
elif current_page == "Demo Data Management":
    render_demo_management(navigate)
else:
    render_dashboard(navigate)
