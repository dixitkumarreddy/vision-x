"""Google Gemini API integration for structured, non-diagnostic intake analysis.

Safety guarantees:
- Loads GEMINI_API_KEY exclusively from environment / .env (never logged or returned).
- Uses the official google-genai SDK.
- Requests structured JSON output and validates every response before storing.
- Never fabricates an AI response on error; returns a structured failure status instead.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

from config import GEMINI_MODEL
from utils.validators import validate_gemini_analysis_payload

load_dotenv()

SYSTEM_INSTRUCTION = """You are TriageFlow AI, an emergency intake documentation assistant supporting hospital triage staff.

STRICT SAFETY RULES:
1. NEVER provide a definitive diagnosis.
2. NEVER prescribe medication or recommend treatment independently.
3. NEVER make autonomous clinical decisions or assign a final clinical priority.
4. NEVER treat missing, blank, or unrecorded values as normal findings.
5. NEVER invent symptoms, vital signs, or medical history that were not provided.
6. Clearly distinguish patient-reported information from potential warning concerns.
7. Highlight missing information and any contradictory statements/readings.
8. State uncertainty and note that further clinical assessment by qualified staff is required.
9. Return ONLY a valid JSON object matching the exact schema requested.
"""


def _get_api_key(override: str | None = None) -> str:
    if override is not None:
        return override.strip()
    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        import streamlit as st
        return str(st.secrets.get("GEMINI_API_KEY", "")).strip()
    except Exception:
        return ""


def _build_client(api_key: str | None = None) -> genai.Client:
    key = _get_api_key(api_key)
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not configured in .env or Streamlit secrets.")
    return genai.Client(api_key=key)


def _format_patient_prompt(patient: dict[str, Any], missing_fields: list[str] | None = None) -> str:
    def _val(key: str) -> str:
        v = patient.get(key)
        if v is None or (isinstance(v, str) and not v.strip()):
            return "NOT RECORDED (missing — do NOT assume normal)"
        return str(v)

    missing_summary = ", ".join(missing_fields) if missing_fields else "None detected by rule check"

    return f"""Analyze the following synthetic/emergency intake record and return a JSON object with this exact schema:

{{
  "patient_id": "{patient.get('patient_id', 'UNKNOWN')}",
  "complaint_summary": "Brief neutral summary of the reported complaint",
  "reported_symptoms": ["symptom 1", "symptom 2"],
  "potential_warning_signs": ["objective concern based ONLY on reported data"],
  "missing_information": ["missing field or detail"],
  "contradictory_information": ["any inconsistency between narrative and vitals, or empty list"],
  "review_flags": ["concise staff review flag"],
  "review_explanation": "Clear explanation of why further staff clinical review may be warranted",
  "uncertainty": "Limitations and statement that further clinical assessment is required",
  "requires_staff_review": true
}}

PATIENT INTAKE RECORD:
- Patient ID: {_val('patient_id')}
- Age: {_val('age')}
- Sex: {_val('sex')}
- Arrival Time: {_val('arrival_time')}
- Primary Complaint: {_val('complaint')}
- Reported Symptoms: {_val('symptoms')}
- Symptom Onset: {_val('symptom_onset')}
- Pain Severity (0-10): {_val('pain_severity')}
- Heart Rate (bpm): {_val('heart_rate')}
- Blood Pressure (mmHg): {_val('blood_pressure')}
- Oxygen Saturation SpO2 (%): {_val('spo2')}
- Respiratory Rate (breaths/min): {_val('respiratory_rate')}
- Body Temperature (°C): {_val('temperature')}
- Relevant Medical History: {_val('medical_history')}
- Existing Conditions: {_val('existing_conditions')}
- Allergies: {_val('allergies')}
- Current Medications: {_val('medications')}
- Additional Notes: {_val('additional_notes')}
- Rule-Engine Detected Missing Fields: {missing_summary}
"""


def _extract_json_object(raw_text: str) -> Any:
    """Safely parse JSON even if the model wraps it in markdown fences."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def analyze_patient_with_gemini(
    patient: dict[str, Any],
    missing_fields: list[str] | None = None,
    model_name: str | None = None,
    client_override: Any | None = None,
) -> dict[str, Any]:
    """Run structured AI-assisted intake analysis on a patient record.

    Returns a dict:
        {
            "ok": bool,
            "status": "completed" | "failed",
            "analysis": dict | None,
            "error": str | None,
            "model": str,
        }
    """
    patient_id = str(patient.get("patient_id") or "UNKNOWN")
    model = (model_name or GEMINI_MODEL or "gemini-3.5-flash-lite").strip()

    try:
        client = client_override if client_override is not None else _build_client()
        prompt = _format_patient_prompt(patient, missing_fields=missing_fields)

        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            response_mime_type="application/json",
            temperature=0.2,
        )

        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config=config,
        )

        raw_text = getattr(response, "text", None)
        if not raw_text or not str(raw_text).strip():
            return {
                "ok": False,
                "status": "failed",
                "analysis": None,
                "error": "Gemini returned an empty response.",
                "model": model,
            }

        try:
            parsed = _extract_json_object(str(raw_text))
        except json.JSONDecodeError as exc:
            return {
                "ok": False,
                "status": "failed",
                "analysis": None,
                "error": f"Gemini returned invalid JSON ({exc.msg}).",
                "model": model,
            }

        validated, validation_err = validate_gemini_analysis_payload(parsed, patient_id=patient_id)
        if validation_err or validated is None:
            return {
                "ok": False,
                "status": "failed",
                "analysis": None,
                "error": validation_err or "Gemini output failed schema validation.",
                "model": model,
            }

        return {
            "ok": True,
            "status": "completed",
            "analysis": validated,
            "error": None,
            "model": model,
        }

    except Exception as exc:
        err_msg = str(exc).strip()
        # Avoid leaking long tracebacks or accidental key strings
        if "API_KEY" in err_msg.upper() and "not configured" not in err_msg.lower():
            err_msg = "Gemini API authentication error. Verify GEMINI_API_KEY in .env."
        elif "429" in err_msg or "RESOURCE_EXHAUSTED" in err_msg.upper() or "rate" in err_msg.lower():
            err_msg = "Gemini API rate limit reached. Patient saved; please retry AI analysis later."
        elif "503" in err_msg or "UNAVAILABLE" in err_msg.upper() or "high demand" in err_msg.lower():
            err_msg = "Gemini service temporarily busy (503). Patient saved; please retry AI analysis shortly."
        elif "timeout" in err_msg.lower() or "deadline" in err_msg.lower():
            err_msg = "Gemini API request timed out. Patient saved; please retry AI analysis."
        elif not err_msg:
            err_msg = f"Gemini API error ({type(exc).__name__})."
        elif len(err_msg) > 220:
            err_msg = err_msg[:220] + "..."

        return {
            "ok": False,
            "status": "failed",
            "analysis": None,
            "error": err_msg,
            "model": model,
        }


def is_gemini_configured() -> bool:
    return bool(_get_api_key())
