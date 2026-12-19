"""Deterministic, staff-configurable triage rule engine for CarePriority.

IMPORTANT:
This engine is strictly separated from Gemini AI.
Free-form AI responses NEVER independently determine the final review priority.
All thresholds represent a clearly labeled simulated prototype workflow policy
and are NOT clinically validated.
"""

from __future__ import annotations

from typing import Any

from config import (
    CORE_VITAL_FIELDS,
    IMMEDIATE_KEYWORDS,
    IMPORTANT_CONTEXT_FIELDS,
    PRIORITY_AWAITING_INFO,
    PRIORITY_EMERGENCY,
    PRIORITY_IMMEDIATE,
    PRIORITY_RANK,
    PRIORITY_REVIEWED,
    PRIORITY_STANDARD,
    PRIORITY_URGENT,
    URGENT_KEYWORDS,
    VITAL_THRESHOLDS,
    WORKFLOW_COMPLETED,
    WORKFLOW_EMERGENCY,
    WORKFLOW_REVIEW_REQUIRED,
    WORKFLOW_UNDER_REVIEW,
    WORKFLOW_WAITING,
)
from utils.validators import parse_blood_pressure


def _check_missing_information(patient: dict[str, Any]) -> tuple[list[str], list[str], list[str]]:
    """Return (all_missing, critical_missing, context_missing)."""
    critical_missing: list[str] = []
    context_missing: list[str] = []

    if not (patient.get("complaint") or "").strip():
        critical_missing.append("Primary Complaint")
    if patient.get("age") is None:
        critical_missing.append("Age")
    for field_key, label in CORE_VITAL_FIELDS:
        val = patient.get(field_key)
        if val is None or (isinstance(val, str) and not val.strip()):
            critical_missing.append(label)

    if patient.get("pain_severity") is None:
        context_missing.append("Pain Severity")
    for field_key, label in IMPORTANT_CONTEXT_FIELDS:
        val = patient.get(field_key)
        if val is None or (isinstance(val, str) and not val.strip()):
            context_missing.append(label)

    return critical_missing + context_missing, critical_missing, context_missing


def build_missing_explanation(critical_missing: list[str], context_missing: list[str], high_risk: bool = False) -> str | None:
    """Create a concise, staff-friendly explanation of missing fields without normalizing them."""
    if not critical_missing and not context_missing:
        return None
    parts: list[str] = []
    if critical_missing:
        shown = ", ".join(critical_missing[:4])
        extra = f" (+{len(critical_missing) - 4} more)" if len(critical_missing) > 4 else ""
        parts.append(f"Missing critical intake data: {shown}{extra}.")
    if context_missing and len(critical_missing) < 3:
        shown_ctx = ", ".join(context_missing[:3])
        parts.append(f"Missing context: {shown_ctx}.")
    if high_risk:
        parts.append("High urgency preserved based on available risk indicators; staff verification required.")
    elif critical_missing:
        parts.append("Never assumed normal — flagged REVIEW REQUIRED until verified by staff.")
    return " ".join(parts)


def evaluate_patient_rules(patient: dict[str, Any]) -> dict[str, Any]:
    """Apply configured simulated triage rules to a patient record.

    Returns:
        {
            "rule_priority": str,
            "priority_rank": int,
            "warning_flags": list[str],
            "missing_information": list[str],
            "explanation": str,
            "has_core_vitals": bool,
        }
    """
    warning_flags: list[str] = []
    immediate_reasons: list[str] = []
    urgent_reasons: list[str] = []

    missing_info, critical_missing, context_missing = _check_missing_information(patient)

    # 1. Check vital sign thresholds (missing values are NEVER treated as normal)
    spo2 = patient.get("spo2")
    if spo2 is not None:
        t = VITAL_THRESHOLDS["spo2"]
        if spo2 < t["immediate_low"]:
            msg = f"Very low SpO2 ({spo2}% < {t['immediate_low']}%)"
            immediate_reasons.append(msg)
            warning_flags.append(msg)
        elif spo2 < t["urgent_low"]:
            msg = f"Low SpO2 ({spo2}% < {t['urgent_low']}%)"
            urgent_reasons.append(msg)
            warning_flags.append(msg)

    hr = patient.get("heart_rate")
    if hr is not None:
        t = VITAL_THRESHOLDS["heart_rate"]
        if hr >= t["immediate_high"] or hr <= t["immediate_low"]:
            msg = f"Extreme heart rate ({hr} bpm)"
            immediate_reasons.append(msg)
            warning_flags.append(msg)
        elif hr >= t["urgent_high"] or hr <= t["urgent_low"]:
            msg = f"Abnormal heart rate ({hr} bpm)"
            urgent_reasons.append(msg)
            warning_flags.append(msg)

    sys_bp, dia_bp, bp_err = parse_blood_pressure(patient.get("blood_pressure"))
    if bp_err:
        warning_flags.append("Invalid blood pressure reading recorded")
    elif sys_bp is not None and dia_bp is not None:
        ts = VITAL_THRESHOLDS["systolic_bp"]
        td = VITAL_THRESHOLDS["diastolic_bp"]
        if sys_bp < ts["immediate_low"] or sys_bp >= ts["immediate_high"] or dia_bp >= td["immediate_high"]:
            msg = f"Critical BP reading ({sys_bp}/{dia_bp} mmHg)"
            immediate_reasons.append(msg)
            warning_flags.append(msg)
        elif sys_bp < ts["urgent_low"] or sys_bp >= ts["urgent_high"] or dia_bp >= td["urgent_high"]:
            msg = f"Elevated/low BP reading ({sys_bp}/{dia_bp} mmHg)"
            urgent_reasons.append(msg)
            warning_flags.append(msg)

    rr = patient.get("respiratory_rate")
    if rr is not None:
        t = VITAL_THRESHOLDS["respiratory_rate"]
        if rr >= t["immediate_high"] or rr <= t["immediate_low"]:
            msg = f"Extreme respiratory rate ({rr}/min)"
            immediate_reasons.append(msg)
            warning_flags.append(msg)
        elif rr >= t["urgent_high"] or rr <= t["urgent_low"]:
            msg = f"Abnormal respiratory rate ({rr}/min)"
            urgent_reasons.append(msg)
            warning_flags.append(msg)

    temp = patient.get("temperature")
    if temp is not None:
        t = VITAL_THRESHOLDS["temperature"]
        if temp >= t["immediate_high"] or temp <= t["immediate_low"]:
            msg = f"Extreme temperature ({temp}°C)"
            immediate_reasons.append(msg)
            warning_flags.append(msg)
        elif temp >= t["urgent_high"] or temp <= t["urgent_low"]:
            msg = f"Elevated/low temperature ({temp}°C)"
            urgent_reasons.append(msg)
            warning_flags.append(msg)

    pain = patient.get("pain_severity")
    if pain is not None:
        t = VITAL_THRESHOLDS["pain_severity"]
        if pain >= t["immediate_high"]:
            msg = f"Severe reported pain ({pain}/10)"
            urgent_reasons.append(msg)
            warning_flags.append(msg)
        elif pain >= t["urgent_high"]:
            msg = f"High reported pain ({pain}/10)"
            warning_flags.append(msg)

    # 2. Check complaint & symptom keywords (flagging only, never diagnostic)
    text_blob = " ".join(
        [
            str(patient.get("complaint") or ""),
            str(patient.get("symptoms") or ""),
            str(patient.get("additional_notes") or ""),
        ]
    ).lower()

    for kw in IMMEDIATE_KEYWORDS:
        if kw in text_blob:
            msg = f"High-priority complaint indicator: '{kw}'"
            immediate_reasons.append(msg)
            if msg not in warning_flags:
                warning_flags.append(msg)
            break  # avoid noisy duplicate keyword flags

    if not immediate_reasons:
        for kw in URGENT_KEYWORDS:
            if kw in text_blob:
                msg = f"Urgent review indicator: '{kw}'"
                urgent_reasons.append(msg)
                if msg not in warning_flags:
                    warning_flags.append(msg)
                break

    # 3. Missing core vitals & REVIEW REQUIRED check (missing != normal)
    core_missing = [
        label for field_key, label in CORE_VITAL_FIELDS if patient.get(field_key) is None
        or (isinstance(patient.get(field_key), str) and not patient.get(field_key).strip())
    ]
    has_core_vitals = len(core_missing) == 0
    no_complaint = not (patient.get("complaint") or "").strip()
    high_risk = bool(immediate_reasons or urgent_reasons)

    # Flag REVIEW REQUIRED whenever critical intake info is missing (even if high urgency is preserved!)
    review_required = bool(len(core_missing) >= 2 or no_complaint or (patient.get("age") is None and core_missing))
    missing_explanation = build_missing_explanation(critical_missing, context_missing, high_risk=high_risk)

    # 4. Determine rule-based review category (never downgrades high-risk incomplete cases!)
    if immediate_reasons:
        priority = PRIORITY_IMMEDIATE
        explanation = "Rule-based immediate review triggered: " + "; ".join(immediate_reasons)
        if review_required:
            explanation += f" Also flagged REVIEW REQUIRED ({len(core_missing)} core vital(s) unrecorded)."
    elif urgent_reasons:
        priority = PRIORITY_URGENT
        explanation = "Rule-based urgent review triggered: " + "; ".join(urgent_reasons)
        if review_required:
            explanation += f" Also flagged REVIEW REQUIRED ({len(core_missing)} core vital(s) unrecorded)."
    elif review_required:
        priority = PRIORITY_AWAITING_INFO
        explanation = missing_explanation or (
            "Key intake information is missing. Missing data is NOT treated as normal; staff verification is required."
        )
    else:
        priority = PRIORITY_STANDARD
        if core_missing:
            explanation = (
                "No configured threshold warnings triggered on recorded values. "
                f"Incomplete field(s) remain unverified: {', '.join(core_missing)}."
            )
        else:
            explanation = (
                "Recorded values fall within configured simulated standard review thresholds. "
                "Clinical confirmation by staff is still required."
            )

    if review_required and priority not in {PRIORITY_IMMEDIATE, PRIORITY_URGENT}:
        queue_reason = "Flagged REVIEW REQUIRED due to missing critical intake fields — kept ahead of fully-documented routine cases."
    elif immediate_reasons:
        queue_reason = "Elevated to top non-emergency tier: " + immediate_reasons[0]
    elif urgent_reasons:
        queue_reason = "Prioritized for urgent review: " + urgent_reasons[0]
    else:
        queue_reason = "Ordered by arrival time within standard waiting tier."

    return {
        "rule_priority": priority,
        "priority_rank": PRIORITY_RANK.get(priority, 4),
        "warning_flags": warning_flags,
        "missing_information": missing_info,
        "review_required": review_required,
        "missing_explanation": missing_explanation,
        "queue_position_reason": queue_reason,
        "explanation": explanation,
        "has_core_vitals": has_core_vitals,
    }


def derive_workflow_status(
    current_status: str,
    is_emergency: bool = False,
    assigned_doctor_id: str | None = None,
    review_required: bool = False,
) -> str:
    """Map underlying priority/assignment state to one of the 5 operational statuses."""
    if current_status == PRIORITY_REVIEWED:
        return WORKFLOW_COMPLETED
    if assigned_doctor_id:
        return WORKFLOW_UNDER_REVIEW
    if is_emergency or current_status == PRIORITY_EMERGENCY:
        return WORKFLOW_EMERGENCY
    if review_required or current_status == PRIORITY_AWAITING_INFO:
        return WORKFLOW_REVIEW_REQUIRED
    return WORKFLOW_WAITING


def resolve_effective_priority(
    existing_patient: dict[str, Any] | None,
    rule_result: dict[str, Any],
    is_reassessment: bool = False,
) -> tuple[str, str, int, list[str], bool]:
    """Resolve effective priority respecting staff override precedence.

    Safety rule:
    - Do NOT automatically downgrade a staff-assigned priority based only on AI
      or an isolated improved reading.
    - Escalations to a higher urgency rank ARE flagged and surfaced.
    """
    rule_priority = rule_result["rule_priority"]
    rule_rank = PRIORITY_RANK.get(rule_priority, 4)
    flags = list(rule_result["warning_flags"])
    needs_reassessment = False

    # Absolute precedence: EMERGENCY patients can NEVER be downgraded by Gemini or normal rules
    if existing_patient and (
        existing_patient.get("is_emergency")
        or existing_patient.get("current_review_priority") == PRIORITY_EMERGENCY
    ):
        em_status = existing_patient.get("current_review_status")
        if em_status == PRIORITY_REVIEWED:
            return PRIORITY_EMERGENCY, PRIORITY_REVIEWED, PRIORITY_RANK[PRIORITY_REVIEWED], flags, False
        if "EMERGENCY direct intake — pinned at top of queue" not in flags:
            flags.insert(0, "EMERGENCY direct intake — pinned at top of queue")
        return PRIORITY_EMERGENCY, PRIORITY_EMERGENCY, PRIORITY_RANK[PRIORITY_EMERGENCY], flags, False

    if existing_patient and existing_patient.get("staff_override"):
        staff_priority = existing_patient.get("staff_assigned_priority") or existing_patient.get(
            "current_review_priority"
        )
        staff_rank = PRIORITY_RANK.get(staff_priority, 4)

        if is_reassessment and rule_rank < staff_rank:
            # New readings suggest higher concern than existing staff override -> alert staff
            needs_reassessment = True
            flags.append(
                f"Escalation alert: new readings meet '{rule_priority}' criteria (higher than staff override '{staff_priority}')"
            )
        # Preserve staff-assigned priority until staff explicitly changes it
        return staff_priority, staff_priority, staff_rank, flags, needs_reassessment

    if is_reassessment and existing_patient:
        prev_status = existing_patient.get("current_review_status")
        if prev_status == PRIORITY_REVIEWED and rule_rank <= PRIORITY_RANK[PRIORITY_URGENT]:
            needs_reassessment = True
            flags.append("Patient was previously marked Reviewed; new readings triggered elevated review flag.")

    return rule_priority, rule_priority, rule_rank, flags, needs_reassessment
