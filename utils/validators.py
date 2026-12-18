"""Input validation helpers for patient intake and reassessment.

Strict policy:
- Blank/missing values remain None (never silently converted to normal values).
- Values outside plausible physiological/input ranges raise clear validation errors.
"""

from __future__ import annotations

import re
from typing import Any

from config import INPUT_RANGES

BP_PATTERN = re.compile(r"^\s*(\d{2,3})\s*/\s*(\d{2,3})\s*$")


def clean_optional_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def parse_blood_pressure(bp_str: str | None) -> tuple[int | None, int | None, str | None]:
    """Parse 'systolic/diastolic' string. Returns (sys, dia, error_message)."""
    cleaned = clean_optional_text(bp_str)
    if cleaned is None:
        return None, None, None

    match = BP_PATTERN.match(cleaned)
    if not match:
        return (
            None,
            None,
            "Blood pressure must be in 'SYS/DIA' format (e.g., 120/80) or left blank.",
        )

    systolic = int(match.group(1))
    diastolic = int(match.group(2))
    sys_min, sys_max = INPUT_RANGES["systolic_bp"]
    dia_min, dia_max = INPUT_RANGES["diastolic_bp"]

    if not (sys_min <= systolic <= sys_max):
        return None, None, f"Systolic BP must be between {sys_min} and {sys_max} mmHg."
    if not (dia_min <= diastolic <= dia_max):
        return None, None, f"Diastolic BP must be between {dia_min} and {dia_max} mmHg."
    if diastolic >= systolic:
        return None, None, "Diastolic BP must be lower than systolic BP."

    return systolic, diastolic, None


def _parse_optional_number(
    raw_value: Any,
    field_key: str,
    label: str,
    as_int: bool = False,
) -> tuple[int | float | None, str | None]:
    if raw_value is None:
        return None, None
    if isinstance(raw_value, str) and not raw_value.strip():
        return None, None

    try:
        num = float(raw_value)
    except (TypeError, ValueError):
        return None, f"{label} must be a valid number or left blank."

    if num != num:  # NaN check
        return None, None

    low, high = INPUT_RANGES[field_key]
    if not (low <= num <= high):
        return None, f"{label} must be between {low} and {high}."

    if as_int:
        if not num.is_integer():
            return None, f"{label} must be a whole number."
        return int(num), None

    return round(num, 1), None


def validate_patient_input(raw: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Validate and normalize intake or update payload without inventing defaults."""
    errors: list[str] = []
    cleaned: dict[str, Any] = {}

    age, err = _parse_optional_number(raw.get("age"), "age", "Age", as_int=True)
    if err:
        errors.append(err)
    cleaned["age"] = age

    pain, err = _parse_optional_number(
        raw.get("pain_severity"), "pain_severity", "Pain severity", as_int=True
    )
    if err:
        errors.append(err)
    cleaned["pain_severity"] = pain

    hr, err = _parse_optional_number(
        raw.get("heart_rate"), "heart_rate", "Heart rate"
    )
    if err:
        errors.append(err)
    cleaned["heart_rate"] = hr

    spo2, err = _parse_optional_number(raw.get("spo2"), "spo2", "Oxygen saturation (SpO2)")
    if err:
        errors.append(err)
    cleaned["spo2"] = spo2

    rr, err = _parse_optional_number(
        raw.get("respiratory_rate"), "respiratory_rate", "Respiratory rate"
    )
    if err:
        errors.append(err)
    cleaned["respiratory_rate"] = rr

    temp, err = _parse_optional_number(
        raw.get("temperature"), "temperature", "Body temperature"
    )
    if err:
        errors.append(err)
    cleaned["temperature"] = temp

    raw_bp = clean_optional_text(raw.get("blood_pressure"))
    sys_bp, dia_bp, bp_err = parse_blood_pressure(raw_bp)
    if bp_err:
        errors.append(bp_err)
        cleaned["blood_pressure"] = None
    elif sys_bp is not None and dia_bp is not None:
        cleaned["blood_pressure"] = f"{sys_bp}/{dia_bp}"
    else:
        cleaned["blood_pressure"] = None

    for key in [
        "name_or_identifier",
        "sex",
        "complaint",
        "symptoms",
        "symptom_onset",
        "medical_history",
        "existing_conditions",
        "allergies",
        "medications",
        "additional_notes",
    ]:
        cleaned[key] = clean_optional_text(raw.get(key))

    if raw.get("arrival_time"):
        cleaned["arrival_time"] = str(raw["arrival_time"]).strip()

    return cleaned, errors


def validate_gemini_analysis_payload(payload: Any, patient_id: str) -> tuple[dict[str, Any] | None, str | None]:
    """Validate structured JSON output from Gemini before persisting it."""
    if not isinstance(payload, dict):
        return None, "Gemini output was not a JSON object."

    def _as_str_list(val: Any) -> list[str]:
        if isinstance(val, list):
            return [str(x).strip() for x in val if str(x).strip()]
        if isinstance(val, str) and val.strip():
            return [val.strip()]
        return []

    requires_review_raw = payload.get("requires_staff_review")
    if isinstance(requires_review_raw, bool):
        requires_review = requires_review_raw
    else:
        requires_review = str(requires_review_raw).strip().lower() in {"true", "yes", "1"}

    normalized = {
        "patient_id": str(payload.get("patient_id") or patient_id).strip(),
        "complaint_summary": str(payload.get("complaint_summary") or "").strip(),
        "reported_symptoms": _as_str_list(payload.get("reported_symptoms")),
        "potential_warning_signs": _as_str_list(payload.get("potential_warning_signs")),
        "missing_information": _as_str_list(payload.get("missing_information")),
        "contradictory_information": _as_str_list(payload.get("contradictory_information")),
        "review_flags": _as_str_list(payload.get("review_flags")),
        "review_explanation": str(payload.get("review_explanation") or "").strip(),
        "uncertainty": str(
            payload.get("uncertainty") or "Further clinical assessment is required."
        ).strip(),
        "requires_staff_review": requires_review,
    }

    if not normalized["complaint_summary"] and not normalized["review_explanation"]:
        return None, "Gemini JSON was missing both complaint_summary and review_explanation."

    return normalized, None
