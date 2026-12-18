"""Core patient workflow orchestration service.

Connects validation, SQLite persistence, rule-based triage evaluation,
Gemini AI-assisted intake analysis, reassessment history, staff overrides,
dashboard metrics, and audit logging.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from audit_service import log_event
from config import (
    EVENT_AI_FAILED,
    EVENT_AI_SUCCESS,
    EVENT_EMERGENCY_REGISTERED,
    EVENT_MARKED_REVIEWED,
    EVENT_PATIENT_DELETED,
    EVENT_REASSESSED,
    EVENT_REGISTERED,
    EVENT_STAFF_OVERRIDE,
    EVENT_STATUS_CHANGED,
    EVENT_UPDATED,
    PRIORITY_EMERGENCY,
    PRIORITY_IMMEDIATE,
    PRIORITY_RANK,
    PRIORITY_REVIEWED,
    PRIORITY_URGENT,
    SURGE_THRESHOLD_PER_HOUR,
)
from database import get_connection, init_db
from gemini_service import analyze_patient_with_gemini
from triage_engine import evaluate_patient_rules, resolve_effective_priority
from utils.formatting import build_vitals_snapshot, now_iso, safe_json_loads
from utils.validators import validate_patient_input


def generate_next_patient_id(db_path: Path | str | None = None) -> str:
    """Generate sequential ID like P-001, P-002, ..."""
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT patient_id FROM patients").fetchall()
    max_num = 0
    for row in rows:
        pid = str(row["patient_id"] or "")
        if pid.startswith("P-") and pid[2:].isdigit():
            max_num = max(max_num, int(pid[2:]))
    return f"P-{max_num + 1:03d}"


def _hydrate_patient(row: Any) -> dict[str, Any]:
    data = dict(row)
    data["warning_flags"] = safe_json_loads(data.get("warning_flags_json"), [])
    data["missing_information"] = safe_json_loads(data.get("missing_info_json"), [])
    data["staff_override"] = bool(data.get("staff_override"))
    data["needs_reassessment"] = bool(data.get("needs_reassessment"))
    data["is_demo"] = bool(data.get("is_demo"))
    data["is_emergency"] = bool(data.get("is_emergency")) or data.get("current_review_priority") == PRIORITY_EMERGENCY
    return data


def _save_assessment(
    patient_id: str,
    assessment_type: str,
    ai_status: str,
    ai_analysis: dict[str, Any] | None,
    warning_flags: list[str],
    missing_information: list[str],
    explanation: str,
    timestamp: str,
    db_path: Path | str | None = None,
) -> int:
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO patient_assessments (
                patient_id, assessment_type, ai_status, ai_analysis_json,
                warning_flags, missing_information, review_explanation, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                patient_id,
                assessment_type,
                ai_status,
                json.dumps(ai_analysis) if ai_analysis is not None else None,
                json.dumps(warning_flags),
                json.dumps(missing_information),
                explanation,
                timestamp,
            ),
        )
        return int(cur.lastrowid)


def register_patient(
    raw_data: dict[str, Any],
    actor: str = "Intake Nurse",
    run_ai: bool = True,
    is_demo: bool = False,
    patient_id: str | None = None,
    gemini_client_override: Any | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Full intake workflow: validate -> save -> Gemini -> triage rules -> audit."""
    init_db(db_path)
    cleaned, errors = validate_patient_input(raw_data)
    if errors:
        return {"ok": False, "errors": errors, "patient": None, "ai_result": None}

    pid = patient_id or generate_next_patient_id(db_path)
    ts = now_iso()
    arrival_time = cleaned.get("arrival_time") or ts

    record_for_rules = {**cleaned, "patient_id": pid, "arrival_time": arrival_time}
    rule_result = evaluate_patient_rules(record_for_rules)
    effective_priority, effective_status, rank, combined_flags, _ = resolve_effective_priority(
        None, rule_result, is_reassessment=False
    )

    ai_status = "pending" if run_ai else "skipped"
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO patients (
                patient_id, name_or_identifier, age, sex, arrival_time,
                complaint, symptoms, symptom_onset, pain_severity,
                heart_rate, blood_pressure, spo2, respiratory_rate, temperature,
                medical_history, existing_conditions, allergies, medications,
                additional_notes, current_review_priority, current_review_status,
                priority_rank, staff_override, staff_assigned_priority,
                override_reason, override_actor, warning_flags_json,
                missing_info_json, ai_status, needs_reassessment, is_demo,
                created_at, updated_at, last_reassessment_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, NULL, NULL, ?, ?, ?, 0, ?, ?, ?, NULL)
            """,
            (
                pid,
                cleaned.get("name_or_identifier") or f"Synthetic Intake {pid}",
                cleaned.get("age"),
                cleaned.get("sex"),
                arrival_time,
                cleaned.get("complaint"),
                cleaned.get("symptoms"),
                cleaned.get("symptom_onset"),
                cleaned.get("pain_severity"),
                cleaned.get("heart_rate"),
                cleaned.get("blood_pressure"),
                cleaned.get("spo2"),
                cleaned.get("respiratory_rate"),
                cleaned.get("temperature"),
                cleaned.get("medical_history"),
                cleaned.get("existing_conditions"),
                cleaned.get("allergies"),
                cleaned.get("medications"),
                cleaned.get("additional_notes"),
                effective_priority,
                effective_status,
                rank,
                json.dumps(combined_flags),
                json.dumps(rule_result["missing_information"]),
                ai_status,
                1 if is_demo else 0,
                ts,
                ts,
            ),
        )

    log_event(
        event_type=EVENT_REGISTERED,
        actor=actor,
        patient_id=pid,
        previous_value=None,
        new_value=effective_status,
        reason=f"Registered {'demo ' if is_demo else ''}patient intake ({len(rule_result['missing_information'])} missing field(s)).",
        timestamp=ts,
        db_path=db_path,
    )

    ai_result: dict[str, Any] | None = None
    ai_analysis_obj: dict[str, Any] | None = None
    if run_ai:
        ai_result = analyze_patient_with_gemini(
            record_for_rules,
            missing_fields=rule_result["missing_information"],
            client_override=gemini_client_override,
        )
        ai_status = ai_result["status"]
        ai_analysis_obj = ai_result.get("analysis")

        with get_connection(db_path) as conn:
            conn.execute(
                "UPDATE patients SET ai_status = ?, updated_at = ? WHERE patient_id = ?",
                (ai_status, now_iso(), pid),
            )

        if ai_result["ok"]:
            log_event(
                event_type=EVENT_AI_SUCCESS,
                actor="Gemini API",
                patient_id=pid,
                previous_value="pending",
                new_value="completed",
                reason=f"Structured AI intake analysis completed using {ai_result['model']}.",
                db_path=db_path,
            )
        else:
            log_event(
                event_type=EVENT_AI_FAILED,
                actor="Gemini API",
                patient_id=pid,
                previous_value="pending",
                new_value="failed",
                reason=ai_result.get("error") or "AI analysis unavailable.",
                db_path=db_path,
            )

    _save_assessment(
        patient_id=pid,
        assessment_type="initial_intake",
        ai_status=ai_status,
        ai_analysis=ai_analysis_obj,
        warning_flags=combined_flags,
        missing_information=rule_result["missing_information"],
        explanation=rule_result["explanation"],
        timestamp=ts,
        db_path=db_path,
    )

    patient = get_patient(pid, db_path=db_path)
    return {"ok": True, "errors": [], "patient": patient, "ai_result": ai_result}


def register_emergency_patient(
    name_or_identifier: str,
    age: str | int | None,
    condition: str,
    notes: str | None = None,
    actor: str = "Emergency Intake",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Direct emergency registration with absolute top queue priority and NO Gemini dependency."""
    init_db(db_path)
    errors: list[str] = []

    clean_name = (name_or_identifier or "").strip()
    if not clean_name:
        errors.append("Patient name is required.")

    clean_condition = (condition or "").strip()
    if not clean_condition:
        errors.append("Emergency / Condition description is required.")

    parsed_age: int | None = None
    if age is not None and str(age).strip() != "":
        try:
            age_num = float(age)
            if not age_num.is_integer() or not (0 <= int(age_num) <= 125):
                errors.append("Age must be a whole number between 0 and 125 (or left blank).")
            else:
                parsed_age = int(age_num)
        except (TypeError, ValueError):
            errors.append("Age must be a whole number or left blank.")

    if errors:
        return {"ok": False, "errors": errors, "patient": None}

    pid = generate_next_patient_id(db_path)
    ts = now_iso()
    clean_notes = (notes or "").strip() or None
    warning_flags = [
        "EMERGENCY direct intake — pinned at top of queue",
        f"Reported emergency condition: {clean_condition}",
    ]
    missing_info = [
        "Heart Rate",
        "Blood Pressure",
        "Oxygen Saturation (SpO2)",
        "Respiratory Rate",
        "Body Temperature",
    ]
    if parsed_age is None:
        missing_info.insert(0, "Age")

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO patients (
                patient_id, name_or_identifier, age, sex, arrival_time,
                complaint, symptoms, symptom_onset, pain_severity,
                heart_rate, blood_pressure, spo2, respiratory_rate, temperature,
                medical_history, existing_conditions, allergies, medications,
                additional_notes, current_review_priority, current_review_status,
                priority_rank, staff_override, staff_assigned_priority,
                override_reason, override_actor, warning_flags_json,
                missing_info_json, ai_status, needs_reassessment, is_demo,
                is_emergency, created_at, updated_at, last_reassessment_at
            )
            VALUES (?, ?, ?, NULL, ?, ?, NULL, 'Immediate arrival', NULL,
                    NULL, NULL, NULL, NULL, NULL,
                    NULL, NULL, NULL, NULL,
                    ?, ?, ?, ?, 0, NULL, NULL, NULL, ?, ?, 'skipped', 0, 0,
                    1, ?, ?, NULL)
            """,
            (
                pid,
                clean_name,
                parsed_age,
                ts,
                clean_condition,
                clean_notes,
                PRIORITY_EMERGENCY,
                PRIORITY_EMERGENCY,
                PRIORITY_RANK[PRIORITY_EMERGENCY],
                json.dumps(warning_flags),
                json.dumps(missing_info),
                ts,
                ts,
            ),
        )

    _save_assessment(
        patient_id=pid,
        assessment_type="emergency_direct_intake",
        ai_status="skipped",
        ai_analysis=None,
        warning_flags=warning_flags,
        missing_information=missing_info,
        explanation="Direct emergency registration bypassed AI wait and pinned patient at top of queue.",
        timestamp=ts,
        db_path=db_path,
    )

    log_event(
        event_type=EVENT_EMERGENCY_REGISTERED,
        actor=actor or "Emergency Intake",
        patient_id=pid,
        previous_value=None,
        new_value=PRIORITY_EMERGENCY,
        reason=f"Emergency registration: {clean_condition}" + (f" | Notes: {clean_notes}" if clean_notes else ""),
        timestamp=ts,
        db_path=db_path,
    )

    return {"ok": True, "errors": [], "patient": get_patient(pid, db_path=db_path)}


def retry_ai_analysis(
    patient_id: str,
    actor: str = "Staff User",
    gemini_client_override: Any | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Retry Gemini AI intake analysis for an existing patient record."""
    patient = get_patient(patient_id, db_path=db_path)
    if not patient:
        return {"ok": False, "error": f"Patient {patient_id} not found.", "ai_result": None}

    rule_result = evaluate_patient_rules(patient)
    ai_result = analyze_patient_with_gemini(
        patient,
        missing_fields=rule_result["missing_information"],
        client_override=gemini_client_override,
    )
    ts = now_iso()

    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE patients SET ai_status = ?, updated_at = ? WHERE patient_id = ?",
            (ai_result["status"], ts, patient_id),
        )

    _save_assessment(
        patient_id=patient_id,
        assessment_type="ai_retry",
        ai_status=ai_result["status"],
        ai_analysis=ai_result.get("analysis"),
        warning_flags=patient.get("warning_flags", []),
        missing_information=rule_result["missing_information"],
        explanation=rule_result["explanation"],
        timestamp=ts,
        db_path=db_path,
    )

    log_event(
        event_type=EVENT_AI_SUCCESS if ai_result["ok"] else EVENT_AI_FAILED,
        actor=actor,
        patient_id=patient_id,
        previous_value=patient.get("ai_status"),
        new_value=ai_result["status"],
        reason=(
            "Manual AI analysis retry succeeded."
            if ai_result["ok"]
            else (ai_result.get("error") or "AI retry failed.")
        ),
        timestamp=ts,
        db_path=db_path,
    )

    return {"ok": ai_result["ok"], "error": ai_result.get("error"), "ai_result": ai_result}


def reassess_patient(
    patient_id: str,
    updates: dict[str, Any],
    actor: str = "Triage Nurse",
    notes: str | None = None,
    run_ai: bool = True,
    gemini_client_override: Any | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Reassess an existing patient, preserve prior vitals, re-run rules & optional AI."""
    existing = get_patient(patient_id, db_path=db_path)
    if not existing:
        return {"ok": False, "errors": [f"Patient {patient_id} not found."], "patient": None}

    cleaned, errors = validate_patient_input({**existing, **updates})
    if errors:
        return {"ok": False, "errors": errors, "patient": existing}

    ts = now_iso()
    prev_vitals = build_vitals_snapshot(existing)
    new_vitals = build_vitals_snapshot(cleaned)
    prev_status = existing["current_review_status"]

    rule_result = evaluate_patient_rules({**cleaned, "patient_id": patient_id})
    effective_priority, effective_status, rank, combined_flags, needs_reassessment = (
        resolve_effective_priority(existing, rule_result, is_reassessment=True)
    )

    # Preserve vital history
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO vital_history (
                patient_id, previous_vitals, updated_vitals,
                symptoms_update, notes, actor, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                patient_id,
                json.dumps(prev_vitals),
                json.dumps(new_vitals),
                cleaned.get("symptoms"),
                notes or cleaned.get("additional_notes"),
                actor,
                ts,
            ),
        )

        conn.execute(
            """
            UPDATE patients
            SET complaint = ?, symptoms = ?, symptom_onset = ?, pain_severity = ?,
                heart_rate = ?, blood_pressure = ?, spo2 = ?, respiratory_rate = ?, temperature = ?,
                medical_history = ?, existing_conditions = ?, allergies = ?, medications = ?,
                additional_notes = ?, current_review_priority = ?, current_review_status = ?,
                priority_rank = ?, warning_flags_json = ?, missing_info_json = ?,
                needs_reassessment = ?, updated_at = ?, last_reassessment_at = ?
            WHERE patient_id = ?
            """,
            (
                cleaned.get("complaint"),
                cleaned.get("symptoms"),
                cleaned.get("symptom_onset"),
                cleaned.get("pain_severity"),
                cleaned.get("heart_rate"),
                cleaned.get("blood_pressure"),
                cleaned.get("spo2"),
                cleaned.get("respiratory_rate"),
                cleaned.get("temperature"),
                cleaned.get("medical_history"),
                cleaned.get("existing_conditions"),
                cleaned.get("allergies"),
                cleaned.get("medications"),
                cleaned.get("additional_notes"),
                effective_priority,
                effective_status,
                rank,
                json.dumps(combined_flags),
                json.dumps(rule_result["missing_information"]),
                1 if needs_reassessment else 0,
                ts,
                ts,
                patient_id,
            ),
        )

    log_event(
        event_type=EVENT_REASSESSED,
        actor=actor,
        patient_id=patient_id,
        previous_value=json.dumps(prev_vitals),
        new_value=json.dumps(new_vitals),
        reason=notes or "Patient vitals/symptoms reassessed.",
        timestamp=ts,
        db_path=db_path,
    )

    if effective_status != prev_status:
        log_event(
            event_type=EVENT_STATUS_CHANGED,
            actor="Triage Engine",
            patient_id=patient_id,
            previous_value=prev_status,
            new_value=effective_status,
            reason=rule_result["explanation"],
            timestamp=ts,
            db_path=db_path,
        )

    ai_result: dict[str, Any] | None = None
    ai_status = existing.get("ai_status", "skipped")
    ai_analysis_obj: dict[str, Any] | None = None
    if run_ai:
        ai_result = analyze_patient_with_gemini(
            {**cleaned, "patient_id": patient_id, "arrival_time": existing["arrival_time"]},
            missing_fields=rule_result["missing_information"],
            client_override=gemini_client_override,
        )
        ai_status = ai_result["status"]
        ai_analysis_obj = ai_result.get("analysis")

        with get_connection(db_path) as conn:
            conn.execute(
                "UPDATE patients SET ai_status = ? WHERE patient_id = ?",
                (ai_status, patient_id),
            )

        log_event(
            event_type=EVENT_AI_SUCCESS if ai_result["ok"] else EVENT_AI_FAILED,
            actor="Gemini API",
            patient_id=patient_id,
            previous_value=existing.get("ai_status"),
            new_value=ai_status,
            reason=(
                "Reassessment AI analysis completed."
                if ai_result["ok"]
                else (ai_result.get("error") or "Reassessment AI analysis unavailable.")
            ),
            timestamp=ts,
            db_path=db_path,
        )

    _save_assessment(
        patient_id=patient_id,
        assessment_type="reassessment",
        ai_status=ai_status,
        ai_analysis=ai_analysis_obj,
        warning_flags=combined_flags,
        missing_information=rule_result["missing_information"],
        explanation=rule_result["explanation"],
        timestamp=ts,
        db_path=db_path,
    )

    updated_patient = get_patient(patient_id, db_path=db_path)
    escalated = PRIORITY_RANK.get(effective_status, 4) < PRIORITY_RANK.get(prev_status, 4) or needs_reassessment
    return {
        "ok": True,
        "errors": [],
        "patient": updated_patient,
        "rule_result": rule_result,
        "ai_result": ai_result,
        "previous_status": prev_status,
        "new_status": effective_status,
        "escalated": escalated,
    }


def override_patient_priority(
    patient_id: str,
    new_priority: str,
    reason: str,
    actor: str = "Attending Physician",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Manually override a patient's review priority while preserving prior AI output."""
    if not reason or not reason.strip():
        return {"ok": False, "error": "An override reason is required for the audit log."}

    existing = get_patient(patient_id, db_path=db_path)
    if not existing:
        return {"ok": False, "error": f"Patient {patient_id} not found."}

    prev_priority = existing["current_review_status"]
    new_rank = PRIORITY_RANK.get(new_priority, 4)
    is_em = 1 if new_priority == PRIORITY_EMERGENCY else 0
    ts = now_iso()

    with get_connection(db_path) as conn:
        conn.execute(
            """
            UPDATE patients
            SET current_review_priority = ?,
                current_review_status = ?,
                priority_rank = ?,
                is_emergency = ?,
                staff_override = 1,
                staff_assigned_priority = ?,
                override_reason = ?,
                override_actor = ?,
                needs_reassessment = 0,
                updated_at = ?
            WHERE patient_id = ?
            """,
            (
                new_priority,
                new_priority,
                new_rank,
                is_em,
                new_priority,
                reason.strip(),
                actor.strip() or "Staff User",
                ts,
                patient_id,
            ),
        )

    log_event(
        event_type=EVENT_STAFF_OVERRIDE,
        actor=actor.strip() or "Staff User",
        patient_id=patient_id,
        previous_value=prev_priority,
        new_value=new_priority,
        reason=reason.strip(),
        timestamp=ts,
        db_path=db_path,
    )

    return {"ok": True, "error": None, "patient": get_patient(patient_id, db_path=db_path)}


def mark_patient_reviewed(
    patient_id: str,
    actor: str = "Clinician",
    notes: str | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    existing = get_patient(patient_id, db_path=db_path)
    if not existing:
        return {"ok": False, "error": f"Patient {patient_id} not found."}

    prev_status = existing["current_review_status"]
    ts = now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            """
            UPDATE patients
            SET current_review_status = ?,
                priority_rank = ?,
                needs_reassessment = 0,
                updated_at = ?
            WHERE patient_id = ?
            """,
            (PRIORITY_REVIEWED, PRIORITY_RANK[PRIORITY_REVIEWED], ts, patient_id),
        )

    log_event(
        event_type=EVENT_MARKED_REVIEWED,
        actor=actor,
        patient_id=patient_id,
        previous_value=prev_status,
        new_value=PRIORITY_REVIEWED,
        reason=notes or "Marked as reviewed by staff.",
        timestamp=ts,
        db_path=db_path,
    )
    return {"ok": True, "error": None, "patient": get_patient(patient_id, db_path=db_path)}


def flag_patient_for_reassessment(
    patient_id: str,
    actor: str = "Staff User",
    reason: str = "Flagged for clinical reassessment.",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    existing = get_patient(patient_id, db_path=db_path)
    if not existing:
        return {"ok": False, "error": f"Patient {patient_id} not found."}
    ts = now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE patients SET needs_reassessment = 1, updated_at = ? WHERE patient_id = ?",
            (ts, patient_id),
        )
    log_event(
        event_type=EVENT_UPDATED,
        actor=actor,
        patient_id=patient_id,
        previous_value="needs_reassessment=0",
        new_value="needs_reassessment=1",
        reason=reason,
        timestamp=ts,
        db_path=db_path,
    )
    return {"ok": True, "patient": get_patient(patient_id, db_path=db_path)}


def delete_patient(
    patient_id: str,
    actor: str = "Staff User",
    reason: str = "Deleted individual patient record.",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Delete a single patient record along with its assessments and vital history."""
    existing = get_patient(patient_id, db_path=db_path)
    if not existing:
        return {"ok": False, "error": f"Patient {patient_id} not found."}

    ts = now_iso()
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM vital_history WHERE patient_id = ?", (patient_id,))
        conn.execute("DELETE FROM patient_assessments WHERE patient_id = ?", (patient_id,))
        conn.execute("DELETE FROM patients WHERE patient_id = ?", (patient_id,))

    log_event(
        event_type=EVENT_PATIENT_DELETED,
        actor=actor or "Staff User",
        patient_id=patient_id,
        previous_value=f"{existing.get('name_or_identifier') or patient_id} ({existing['current_review_status']})",
        new_value="DELETED",
        reason=reason.strip() if reason and reason.strip() else "Deleted individual patient record.",
        timestamp=ts,
        db_path=db_path,
    )
    return {"ok": True, "error": None, "deleted_id": patient_id}


def get_patient(patient_id: str, db_path: Path | str | None = None) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM patients WHERE patient_id = ?", (patient_id,)
        ).fetchone()
    return _hydrate_patient(row) if row else None


def get_queue_patients(
    search_id: str = "",
    search_complaint: str = "",
    priority_filter: str = "All",
    status_filter: str = "All",
    warning_filter: str = "All",
    sort_by: str = "Priority",
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Fetch live queue sorted and filtered directly from SQLite."""
    clauses: list[str] = []
    params: list[Any] = []

    if search_id.strip():
        clauses.append("UPPER(patient_id) LIKE ?")
        params.append(f"%{search_id.strip().upper()}%")
    if search_complaint.strip():
        clauses.append("(LOWER(COALESCE(complaint, '')) LIKE ? OR LOWER(COALESCE(symptoms, '')) LIKE ?)")
        q = f"%{search_complaint.strip().lower()}%"
        params.extend([q, q])
    if priority_filter and priority_filter != "All":
        clauses.append("current_review_priority = ?")
        params.append(priority_filter)
    if status_filter and status_filter != "All":
        clauses.append("current_review_status = ?")
        params.append(status_filter)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    order_sql = (
        "ORDER BY CASE WHEN current_review_status = 'EMERGENCY' THEN 0 ELSE 1 END ASC, arrival_time ASC, priority_rank ASC"
        if sort_by == "Arrival Time (Oldest)"
        else (
            "ORDER BY CASE WHEN current_review_status = 'EMERGENCY' THEN 0 ELSE 1 END ASC, arrival_time DESC, priority_rank ASC"
            if sort_by == "Arrival Time (Newest)"
            else "ORDER BY CASE WHEN current_review_status = 'EMERGENCY' THEN 0 ELSE 1 END ASC, priority_rank ASC, arrival_time ASC"
        )
    )

    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM patients {where_sql} {order_sql}", params
        ).fetchall()

    patients = [_hydrate_patient(r) for r in rows]

    if warning_filter == "With Warning Flags":
        patients = [p for p in patients if p["warning_flags"]]
    elif warning_filter == "Missing Info":
        patients = [p for p in patients if p["missing_information"]]
    elif warning_filter == "Staff Overridden":
        patients = [p for p in patients if p["staff_override"]]
    elif warning_filter == "Needs Reassessment":
        patients = [p for p in patients if p["needs_reassessment"]]

    return patients


def get_patient_assessments(patient_id: str, db_path: Path | str | None = None) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM patient_assessments
            WHERE patient_id = ?
            ORDER BY assessment_id DESC
            """,
            (patient_id,),
        ).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d["ai_analysis"] = safe_json_loads(d.get("ai_analysis_json"), None)
        d["warning_flags"] = safe_json_loads(d.get("warning_flags"), [])
        d["missing_information"] = safe_json_loads(d.get("missing_information"), [])
        result.append(d)
    return result


def get_vital_history(patient_id: str, db_path: Path | str | None = None) -> list[dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM vital_history
            WHERE patient_id = ?
            ORDER BY history_id DESC
            """,
            (patient_id,),
        ).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d["previous_vitals"] = safe_json_loads(d.get("previous_vitals"), {})
        d["updated_vitals"] = safe_json_loads(d.get("updated_vitals"), {})
        result.append(d)
    return result


def get_dashboard_metrics(db_path: Path | str | None = None) -> dict[str, Any]:
    """Compute live overview metrics and surge indicator from SQLite."""
    patients = get_queue_patients(db_path=db_path)
    total = len(patients)
    reviewed = sum(1 for p in patients if p["current_review_status"] == PRIORITY_REVIEWED)
    awaiting_review = total - reviewed
    emergency_count = sum(
        1 for p in patients if p["current_review_status"] == PRIORITY_EMERGENCY
    )
    urgent_flags = sum(
        1
        for p in patients
        if p["current_review_status"] in {PRIORITY_EMERGENCY, PRIORITY_IMMEDIATE, PRIORITY_URGENT}
    )
    immediate_count = sum(
        1 for p in patients if p["current_review_status"] == PRIORITY_IMMEDIATE
    )
    with_warnings = sum(1 for p in patients if p["warning_flags"])
    missing_info_count = sum(1 for p in patients if p["missing_information"])
    needs_reassessment = sum(1 for p in patients if p["needs_reassessment"])
    overridden = sum(1 for p in patients if p["staff_override"])
    ai_failed = sum(1 for p in patients if p["ai_status"] == "failed")

    # Calculate arrivals in the most recent 60-minute window ending at latest arrival or now
    arrivals_last_hour = 0
    if patients:
        parsed_times: list[datetime] = []
        for p in patients:
            try:
                parsed_times.append(datetime.fromisoformat(str(p["arrival_time"]).replace("Z", "+00:00")))
            except ValueError:
                pass
        if parsed_times:
            ref_time = max(parsed_times)
            window_start = ref_time - timedelta(minutes=60)
            arrivals_last_hour = sum(1 for t in parsed_times if window_start <= t <= ref_time)

    return {
        "total_patients": total,
        "awaiting_review": awaiting_review,
        "emergency_count": emergency_count,
        "urgent_flagged": urgent_flags,
        "immediate_count": immediate_count,
        "with_warning_flags": with_warnings,
        "missing_info_count": missing_info_count,
        "needs_reassessment": needs_reassessment,
        "reviewed": reviewed,
        "queue_size": awaiting_review,
        "overridden": overridden,
        "ai_failed": ai_failed,
        "arrivals_in_hour": arrivals_last_hour,
        "surge_threshold": SURGE_THRESHOLD_PER_HOUR,
        "surge_active": arrivals_last_hour >= SURGE_THRESHOLD_PER_HOUR,
    }


def clear_all_data(
    actor: str = "Staff User",
    event_type: str = "DEMO_DATA_CLEARED",
    clear_audit: bool = False,
    db_path: Path | str | None = None,
) -> int:
    """Delete all patients, assessments, and vital history cleanly (no stale orphans)."""
    with get_connection(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
        conn.execute("DELETE FROM vital_history")
        conn.execute("DELETE FROM patient_assessments")
        conn.execute("DELETE FROM patients")
        if clear_audit:
            conn.execute("DELETE FROM audit_logs")
    log_event(
        event_type=event_type,
        actor=actor,
        patient_id=None,
        previous_value=f"{count} patients",
        new_value="0 patients",
        reason="Reset/cleared all patient records, assessments, and vital history from SQLite.",
        db_path=db_path,
    )
    return int(count)
