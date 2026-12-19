"""Centralized configuration for CarePriority.

All triage thresholds and review categories are explicitly documented
simulated prototype policies for hackathon demonstration purposes only.
They are NOT clinically validated and do not replace clinical judgment.
"""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Load environment variables from .env in the project root
load_dotenv(BASE_DIR / ".env")

APP_NAME = "CarePriority"
APP_SUBTITLE = "Intelligent Emergency Patient Prioritization System"
APP_FULL_TITLE = "CarePriority – Intelligent Emergency Patient Prioritization System"
HACKATHON_CONTEXT = "EPOCH ZERO Hackathon · Healthcare 2.4 — Forty Patients, One Hour"
DISCLAIMER_TEXT = (
    "Prototype Notice: CarePriority – Intelligent Emergency Patient Prioritization System "
    "is a hackathon demonstration tool using simulated, configurable review rules and "
    "AI-assisted observations to support staff prioritization. It does NOT diagnose patients, "
    "prescribe treatment, or replace clinical judgment."
)

# Database & storage
DB_PATH = Path(os.getenv("DB_PATH", str(DATA_DIR / "triageflow.db")))
if not DB_PATH.is_absolute():
    DB_PATH = BASE_DIR / DB_PATH
SAMPLE_PATIENTS_PATH = DATA_DIR / "sample_patients.json"

# Gemini API configuration (never hardcode or log API keys)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
GEMINI_TIMEOUT_SECONDS = int(os.getenv("GEMINI_TIMEOUT_SECONDS", "25"))

# Surge workload indicator threshold (arrivals in a 60-minute window)
SURGE_THRESHOLD_PER_HOUR = int(os.getenv("SURGE_THRESHOLD_PER_HOUR", "20"))

# Staff-facing review categories (NOT autonomous treatment instructions)
PRIORITY_EMERGENCY = "EMERGENCY"
PRIORITY_IMMEDIATE = "Immediate Clinical Review"
PRIORITY_URGENT = "Urgent Clinical Review"
PRIORITY_STANDARD = "Standard Clinical Review"
PRIORITY_AWAITING_INFO = "Awaiting Information"
PRIORITY_REVIEWED = "Reviewed"

REVIEW_PRIORITIES = [
    PRIORITY_EMERGENCY,
    PRIORITY_IMMEDIATE,
    PRIORITY_URGENT,
    PRIORITY_STANDARD,
    PRIORITY_AWAITING_INFO,
]

REVIEW_STATUSES = [
    PRIORITY_EMERGENCY,
    PRIORITY_IMMEDIATE,
    PRIORITY_URGENT,
    PRIORITY_STANDARD,
    PRIORITY_AWAITING_INFO,
    PRIORITY_REVIEWED,
]

# Lower number = higher position in live review queue (EMERGENCY is always absolute top)
PRIORITY_RANK = {
    PRIORITY_EMERGENCY: 0,
    PRIORITY_IMMEDIATE: 1,
    PRIORITY_URGENT: 2,
    PRIORITY_AWAITING_INFO: 3,
    PRIORITY_STANDARD: 4,
    PRIORITY_REVIEWED: 5,
}

# Simulated, staff-configurable vital sign thresholds (DEMO POLICY ONLY)
VITAL_THRESHOLDS = {
    "spo2": {
        "immediate_low": 90.0,
        "urgent_low": 94.0,
        "label": "Oxygen Saturation (SpO2)",
        "unit": "%",
    },
    "heart_rate": {
        "immediate_high": 130.0,
        "immediate_low": 45.0,
        "urgent_high": 110.0,
        "urgent_low": 55.0,
        "label": "Heart Rate",
        "unit": "bpm",
    },
    "systolic_bp": {
        "immediate_low": 90.0,
        "immediate_high": 200.0,
        "urgent_low": 100.0,
        "urgent_high": 160.0,
        "label": "Systolic Blood Pressure",
        "unit": "mmHg",
    },
    "diastolic_bp": {
        "immediate_high": 120.0,
        "urgent_high": 100.0,
        "label": "Diastolic Blood Pressure",
        "unit": "mmHg",
    },
    "respiratory_rate": {
        "immediate_high": 30.0,
        "immediate_low": 10.0,
        "urgent_high": 22.0,
        "urgent_low": 12.0,
        "label": "Respiratory Rate",
        "unit": "breaths/min",
    },
    "temperature": {
        "immediate_high": 39.5,
        "immediate_low": 35.0,
        "urgent_high": 38.3,
        "urgent_low": 35.5,
        "label": "Body Temperature",
        "unit": "°C",
    },
    "pain_severity": {
        "immediate_high": 9,
        "urgent_high": 7,
        "label": "Pain Severity",
        "unit": "/10",
    },
}

# Plausible input validation ranges (values outside are rejected, never normalized)
INPUT_RANGES = {
    "age": (0, 125),
    "pain_severity": (0, 10),
    "heart_rate": (20, 260),
    "systolic_bp": (40, 300),
    "diastolic_bp": (20, 200),
    "spo2": (40, 100),
    "respiratory_rate": (4, 70),
    "temperature": (30.0, 44.0),
}

# Simulated keyword indicators for primary complaint / symptoms review flagging
IMMEDIATE_KEYWORDS = [
    "chest pain",
    "unresponsive",
    "not breathing",
    "severe shortness of breath",
    "difficulty breathing",
    "stroke",
    "slurred speech",
    "facial droop",
    "one-sided weakness",
    "uncontrolled bleeding",
    "severe bleeding",
    "seizure",
    "anaphylaxis",
    "swollen throat",
    "blue lips",
    "cyanosis",
    "collapse",
    "cardiac arrest",
    "crushing pain",
    "syncope",
]

URGENT_KEYWORDS = [
    "shortness of breath",
    "dyspnea",
    "wheezing",
    "high fever",
    "confusion",
    "disoriented",
    "dizziness",
    "head injury",
    "abdominal pain",
    "vomiting blood",
    "persistent vomiting",
    "allergic reaction",
    "burn",
    "fracture",
    "palpitations",
    "severe headache",
    "sudden headache",
    "trauma",
    "diabetic",
    "low sugar",
]

# Required core vital fields checked for completeness (missing != normal)
CORE_VITAL_FIELDS = [
    ("heart_rate", "Heart Rate"),
    ("blood_pressure", "Blood Pressure"),
    ("spo2", "Oxygen Saturation (SpO2)"),
    ("respiratory_rate", "Respiratory Rate"),
    ("temperature", "Body Temperature"),
]

# Unified operational workflow statuses (displayed across queue, dashboard & doctor console)
WORKFLOW_EMERGENCY = "EMERGENCY"
WORKFLOW_UNDER_REVIEW = "UNDER REVIEW"
WORKFLOW_PAUSED = "PAUSED"
WORKFLOW_REVIEW_REQUIRED = "REVIEW REQUIRED"
WORKFLOW_WAITING = "WAITING"
WORKFLOW_COMPLETED = "REVIEW COMPLETED"

WORKFLOW_STATUSES = [
    WORKFLOW_EMERGENCY,
    WORKFLOW_UNDER_REVIEW,
    WORKFLOW_PAUSED,
    WORKFLOW_REVIEW_REQUIRED,
    WORKFLOW_WAITING,
    WORKFLOW_COMPLETED,
]

# Doctor availability statuses
DOCTOR_AVAILABLE = "AVAILABLE"
DOCTOR_BUSY = "BUSY"

# Default seeded four-doctor roster
DEFAULT_DOCTORS = [
    {
        "doctor_id": "DR-01",
        "name": "Dr. Ananya Rao",
        "specialty": "Emergency Medicine",
        "availability_status": DOCTOR_AVAILABLE,
    },
    {
        "doctor_id": "DR-02",
        "name": "Dr. Vikram Mehta",
        "specialty": "Trauma & Critical Care",
        "availability_status": DOCTOR_AVAILABLE,
    },
    {
        "doctor_id": "DR-03",
        "name": "Dr. Priya Nair",
        "specialty": "Internal Medicine",
        "availability_status": DOCTOR_AVAILABLE,
    },
    {
        "doctor_id": "DR-04",
        "name": "Dr. Arjun Sharma",
        "specialty": "Pediatric & Acute Care",
        "availability_status": DOCTOR_AVAILABLE,
    },
]

# Important intake fields checked for meaningful triage assessment
IMPORTANT_CONTEXT_FIELDS = [
    ("symptom_onset", "Symptom Onset"),
    ("allergies", "Allergies"),
    ("medications", "Current Medications"),
    ("medical_history", "Medical History"),
]

# Audit event types
EVENT_REGISTERED = "PATIENT_REGISTERED"
EVENT_EMERGENCY_REGISTERED = "EMERGENCY_REGISTERED"
EVENT_UPDATED = "PATIENT_UPDATED"
EVENT_AI_SUCCESS = "AI_ASSESSMENT_COMPLETED"
EVENT_AI_FAILED = "AI_ASSESSMENT_FAILED"
EVENT_REASSESSED = "PATIENT_REASSESSED"
EVENT_STATUS_CHANGED = "REVIEW_STATUS_CHANGED"
EVENT_STAFF_OVERRIDE = "STAFF_OVERRIDE"
EVENT_MARKED_REVIEWED = "MARKED_REVIEWED"
EVENT_PATIENT_DELETED = "PATIENT_DELETED"
EVENT_DOCTOR_ASSIGNED = "DOCTOR_ASSIGNED"
EVENT_DOCTOR_RELEASED = "DOCTOR_RELEASED"
EVENT_ASSESSMENT_PAUSED = "ASSESSMENT_PAUSED"
EVENT_ASSESSMENT_RESUMED = "ASSESSMENT_RESUMED"
EVENT_EMERGENCY_REALLOCATION = "EMERGENCY_REALLOCATION"
EVENT_REVIEW_COMPLETED = "REVIEW_COMPLETED"
EVENT_DEMO_LOADED = "DEMO_DATA_LOADED"
EVENT_DEMO_CLEARED = "DEMO_DATA_CLEARED"
EVENT_DEMO_RESET = "DEMO_SCENARIO_RESET"
EVENT_SETTINGS_UPDATED = "SETTINGS_UPDATED"
