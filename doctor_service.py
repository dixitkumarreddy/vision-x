"""Four-doctor assignment and review workflow service backed by SQLite.

Enforces hard operational invariants atomically:
- One doctor can assess only ONE patient at a time.
- One patient cannot be assigned to multiple doctors simultaneously.
- All availability, active assignment, start times, and completion counts persist in SQLite.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from audit_service import log_event
from config import (
    DOCTOR_AVAILABLE,
    DOCTOR_BUSY,
    EVENT_ASSESSMENT_PAUSED,
    EVENT_ASSESSMENT_RESUMED,
    EVENT_DOCTOR_ASSIGNED,
    EVENT_DOCTOR_RELEASED,
    EVENT_EMERGENCY_REALLOCATION,
    EVENT_REVIEW_COMPLETED,
    PRIORITY_AWAITING_INFO,
    PRIORITY_EMERGENCY,
    PRIORITY_IMMEDIATE,
    PRIORITY_RANK,
    PRIORITY_REVIEWED,
    PRIORITY_STANDARD,
    PRIORITY_URGENT,
    WORKFLOW_COMPLETED,
    WORKFLOW_EMERGENCY,
    WORKFLOW_PAUSED,
    WORKFLOW_REVIEW_REQUIRED,
    WORKFLOW_UNDER_REVIEW,
    WORKFLOW_WAITING,
)
from database import get_connection, init_db
from utils.formatting import now_iso


def get_doctors(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Return all doctors ordered by doctor_id along with active patient summary."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT d.*,
                   p.name_or_identifier AS patient_name,
                   p.complaint AS patient_complaint,
                   p.current_review_status AS patient_priority,
                   p.is_emergency AS patient_is_emergency,
                   p.review_required AS patient_review_required
            FROM doctors d
            LEFT JOIN patients p ON p.patient_id = d.current_patient_id
            ORDER BY d.doctor_id ASC
            """
        ).fetchall()
    return [dict(r) for r in rows]


def get_doctor(doctor_id: str, db_path: Path | str | None = None) -> dict[str, Any] | None:
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT d.*,
                   p.name_or_identifier AS patient_name,
                   p.complaint AS patient_complaint,
                   p.current_review_status AS patient_priority
            FROM doctors d
            LEFT JOIN patients p ON p.patient_id = d.current_patient_id
            WHERE d.doctor_id = ?
            """,
            (doctor_id,),
        ).fetchone()
    return dict(row) if row else None


def get_doctor_workload_summary(db_path: Path | str | None = None) -> dict[str, int]:
    docs = get_doctors(db_path=db_path)
    available = sum(1 for d in docs if d["availability_status"] == DOCTOR_AVAILABLE)
    busy = sum(1 for d in docs if d["availability_status"] == DOCTOR_BUSY)
    completed = sum(int(d.get("reviews_completed") or 0) for d in docs)
    return {
        "total_doctors": len(docs),
        "available_doctors": available,
        "busy_doctors": busy,
        "total_reviews_completed": completed,
    }


def _eligible_next_patient_row(conn) -> Any | None:
    """Select the highest-urgency unassigned patient (PAUSED patients resume ahead of routine WAITING)."""
    return conn.execute(
        """
        SELECT * FROM patients
        WHERE current_review_status != ?
          AND (assigned_doctor_id IS NULL OR assigned_doctor_id = '')
        ORDER BY
          CASE WHEN is_emergency = 1 OR current_review_status = 'EMERGENCY' THEN 0 ELSE 1 END ASC,
          priority_rank ASC,
          CASE WHEN workflow_status = 'PAUSED' THEN 0 ELSE 1 END ASC,
          CASE WHEN review_required = 1 THEN 0 ELSE 1 END ASC,
          arrival_time ASC
        LIMIT 1
        """,
        (PRIORITY_REVIEWED,),
    ).fetchone()


def classify_interruption_safety(patient_row: Any) -> tuple[bool, str, str]:
    """Explicit backend safety rule: determine if an ongoing assessment may be safely paused.

    Returns (can_safely_pause, safety_code, explanation).
    - NEVER interrupt EMERGENCY or Immediate Clinical Review (critical/unstable).
    - NEVER auto-interrupt REVIEW REQUIRED / missing critical vitals (uncertain stability).
    - Do NOT auto-interrupt Urgent Clinical Review (requires senior staff judgment).
    - ONLY Standard Clinical Review with verified vitals and no emergency/review-required flags
      may be automatically paused for an incoming emergency.
    """
    status = str(patient_row["current_review_status"] or "")
    is_em = bool(patient_row["is_emergency"]) or status == PRIORITY_EMERGENCY
    rev_req = bool(patient_row["review_required"])
    needs_rea = bool(patient_row["needs_reassessment"])

    if is_em or status == PRIORITY_IMMEDIATE:
        return (
            False,
            "UNSAFE_CRITICAL",
            f"Cannot interrupt: {patient_row['patient_id']} is critical/unstable ({status}).",
        )
    if rev_req or status == PRIORITY_AWAITING_INFO:
        return (
            False,
            "UNCERTAIN_STABILITY",
            f"Cannot determine stability safely: {patient_row['patient_id']} has missing/unverified info (REVIEW REQUIRED). Flagged for immediate staff review.",
        )
    if needs_rea:
        return (
            False,
            "UNCERTAIN_REASSESSMENT",
            f"Cannot auto-interrupt: {patient_row['patient_id']} has an active reassessment alert. Staff judgment required.",
        )
    if status == PRIORITY_URGENT:
        return (
            False,
            "UNSAFE_URGENT",
            f"Not auto-interruptible: {patient_row['patient_id']} is {status}. Senior staff review required.",
        )
    if status == PRIORITY_STANDARD:
        return (
            True,
            "SAFE_LOWER_URGENCY",
            f"Safe to pause: {patient_row['patient_id']} is stable {status} with no active critical/uncertain flags.",
        )
    return (
        False,
        "UNCERTAIN_OTHER",
        f"Cannot verify safe interruption for status '{status}'. Staff review required.",
    )


def evaluate_reallocation_candidates(db_path: Path | str | None = None) -> dict[str, Any]:
    """Inspect all 4 doctors and classify who is available, safely pauseable, or protected."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT d.*,
                   p.patient_id AS patient_id,
                   p.name_or_identifier AS patient_name,
                   p.complaint AS patient_complaint,
                   p.current_review_status,
                   p.priority_rank,
                   p.is_emergency,
                   p.review_required,
                   p.needs_reassessment
            FROM doctors d
            LEFT JOIN patients p ON p.patient_id = d.current_patient_id
            ORDER BY d.doctor_id ASC
            """
        ).fetchall()

    available: list[dict[str, Any]] = []
    safe_candidates: list[dict[str, Any]] = []
    protected: list[dict[str, Any]] = []

    for r in rows:
        d = dict(r)
        if d["availability_status"] == DOCTOR_AVAILABLE or not d["current_patient_id"]:
            available.append(d)
            continue
        can_pause, code, explanation = classify_interruption_safety(r)
        entry = {
            **d,
            "can_safely_pause": can_pause,
            "safety_code": code,
            "safety_reason": explanation,
        }
        if can_pause:
            safe_candidates.append(entry)
        else:
            protected.append(entry)

    # Prefer the lowest-urgency (highest rank), most recently started safe patient
    safe_candidates.sort(
        key=lambda x: (-int(x.get("priority_rank") or 4), str(x.get("review_start_time") or ""))
    )
    return {
        "available": available,
        "safe_candidates": safe_candidates,
        "protected": protected,
    }


def reallocate_doctor_for_emergency(
    doctor_id: str,
    emergency_patient_id: str,
    actor: str = "Emergency Coordinator",
    reason: str | None = None,
    allow_manual_urgent_override: bool = False,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Atomically pause a lower-urgency patient and reassign the doctor to an EMERGENCY patient.

    Safety invariants:
    - NEVER interrupts EMERGENCY or Immediate Clinical Review (even manually).
    - Auto-mode only interrupts SAFE_LOWER_URGENCY (Standard Clinical Review, complete vitals).
    - Preserves all entered patient info & assessment progress; marks interrupted patient PAUSED.
    - Logs both ASSESSMENT_PAUSED and EMERGENCY_REALLOCATION audit entries.
    """
    init_db(db_path)
    ts = now_iso()
    with get_connection(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE;")
        doc = conn.execute("SELECT * FROM doctors WHERE doctor_id = ?", (doctor_id,)).fetchone()
        if not doc:
            return {"ok": False, "error": f"Doctor {doctor_id} not found."}

        em_pat = conn.execute("SELECT * FROM patients WHERE patient_id = ?", (emergency_patient_id,)).fetchone()
        if not em_pat:
            return {"ok": False, "error": f"Emergency patient {emergency_patient_id} not found."}
        if em_pat["assigned_doctor_id"]:
            return {
                "ok": False,
                "error": f"Emergency patient {emergency_patient_id} is already assigned to {em_pat['assigned_doctor_id']}.",
            }
        if em_pat["current_review_status"] == PRIORITY_REVIEWED:
            return {"ok": False, "error": f"Patient {emergency_patient_id} is already completed."}

        paused_pid = doc["current_patient_id"]
        if not paused_pid:
            # Doctor is already free — perform direct assignment instead
            return {"ok": False, "error": f"{doc['name']} is AVAILABLE; assign directly without pausing."}

        cur_pat = conn.execute("SELECT * FROM patients WHERE patient_id = ?", (paused_pid,)).fetchone()
        if not cur_pat:
            return {"ok": False, "error": f"Active patient record {paused_pid} not found."}

        can_pause, code, explanation = classify_interruption_safety(cur_pat)
        if not can_pause:
            if code == "UNSAFE_CRITICAL":
                return {"ok": False, "error": explanation, "safety_code": code}
            if not allow_manual_urgent_override:
                return {"ok": False, "error": explanation, "safety_code": code}

        pause_msg = (reason or "").strip() or (
            f"Paused safely to reassign {doc['name']} ({doctor_id}) to EMERGENCY patient {emergency_patient_id}."
        )

        # 1. Pause the ongoing lower-urgency patient (preserve ALL info & assessment history)
        conn.execute(
            """
            UPDATE patients
            SET assigned_doctor_id = NULL,
                workflow_status = ?,
                paused_from_doctor_id = ?,
                pause_reason = ?,
                paused_at = ?,
                queue_position_reason = ?,
                queue_updated_at = ?,
                updated_at = ?
            WHERE patient_id = ?
            """,
            (
                WORKFLOW_PAUSED,
                doctor_id,
                pause_msg,
                ts,
                f"PAUSED from {doc['name']} ({doctor_id}) for EMERGENCY {emergency_patient_id} — prioritized to resume next.",
                ts,
                ts,
                paused_pid,
            ),
        )
        conn.execute(
            """
            UPDATE doctor_assignments
            SET status = 'PAUSED', completed_at = ?, notes = ?
            WHERE doctor_id = ? AND patient_id = ? AND status = 'ACTIVE'
            """,
            (ts, pause_msg, doctor_id, paused_pid),
        )

        # 2. Immediately assign the doctor to the EMERGENCY patient
        conn.execute(
            """
            UPDATE doctors
            SET availability_status = ?,
                current_patient_id = ?,
                review_start_time = ?,
                review_completion_status = ?,
                updated_at = ?
            WHERE doctor_id = ?
            """,
            (DOCTOR_BUSY, emergency_patient_id, ts, f"Reallocated from {paused_pid}", ts, doctor_id),
        )
        conn.execute(
            """
            UPDATE patients
            SET assigned_doctor_id = ?,
                workflow_status = ?,
                paused_from_doctor_id = NULL,
                pause_reason = NULL,
                paused_at = NULL,
                queue_position_reason = ?,
                queue_updated_at = ?,
                updated_at = ?
            WHERE patient_id = ?
            """,
            (
                doctor_id,
                WORKFLOW_UNDER_REVIEW,
                f"Emergency reallocation: {doc['name']} ({doctor_id}) reassigned from paused {paused_pid}.",
                ts,
                ts,
                emergency_patient_id,
            ),
        )
        conn.execute(
            """
            INSERT INTO doctor_assignments (
                doctor_id, patient_id, assigned_at, completed_at, status, notes, assigned_by
            )
            VALUES (?, ?, ?, NULL, 'ACTIVE', ?, ?)
            """,
            (
                doctor_id,
                emergency_patient_id,
                ts,
                f"Emergency reallocation (paused {paused_pid}). {pause_msg}",
                actor or "Emergency Coordinator",
            ),
        )

    log_event(
        event_type=EVENT_ASSESSMENT_PAUSED,
        actor=actor or "Emergency Coordinator",
        patient_id=paused_pid,
        previous_value=f"{WORKFLOW_UNDER_REVIEW} ({doctor_id})",
        new_value=WORKFLOW_PAUSED,
        reason=pause_msg,
        timestamp=ts,
        db_path=db_path,
    )
    log_event(
        event_type=EVENT_EMERGENCY_REALLOCATION,
        actor=actor or "Emergency Coordinator",
        patient_id=emergency_patient_id,
        previous_value=WORKFLOW_EMERGENCY,
        new_value=f"{WORKFLOW_UNDER_REVIEW} ({doctor_id})",
        reason=f"Reassigned {doc['name']} from safely paused {paused_pid}. {pause_msg}",
        timestamp=ts,
        db_path=db_path,
    )
    return {
        "ok": True,
        "action": "reallocated",
        "doctor_id": doctor_id,
        "doctor_name": doc["name"],
        "emergency_patient_id": emergency_patient_id,
        "paused_patient_id": paused_pid,
        "reason": pause_msg,
    }


def handle_emergency_doctor_assignment(
    emergency_patient_id: str,
    actor: str = "Emergency Coordinator",
    auto_reallocate: bool = True,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Coordinate doctor response for an incoming EMERGENCY patient.

    Order of action:
    1. If a doctor is AVAILABLE -> assign immediately.
    2. Else if a doctor is safely reviewing a lower-urgency Standard patient -> pause & reallocate (when auto_reallocate=True).
    3. Else -> NEVER auto-interrupt critical/uncertain/urgent assessments; flag emergency for immediate staff review.
    """
    state = evaluate_reallocation_candidates(db_path=db_path)

    if state["available"]:
        doc = state["available"][0]
        res = assign_patient_to_doctor(
            doctor_id=doc["doctor_id"],
            patient_id=emergency_patient_id,
            actor=actor,
            notes="Direct emergency assignment to available doctor.",
            db_path=db_path,
        )
        if res["ok"]:
            return {
                "ok": True,
                "action": "assigned_available",
                "doctor_id": doc["doctor_id"],
                "doctor_name": doc["name"],
                "message": f"Assigned directly to available doctor {doc['name']} ({doc['doctor_id']}).",
            }

    if auto_reallocate and state["safe_candidates"]:
        cand = state["safe_candidates"][0]
        res = reallocate_doctor_for_emergency(
            doctor_id=cand["doctor_id"],
            emergency_patient_id=emergency_patient_id,
            actor=actor,
            reason=cand["safety_reason"],
            allow_manual_urgent_override=False,
            db_path=db_path,
        )
        if res["ok"]:
            return {
                **res,
                "message": (
                    f"{res['doctor_name']} ({res['doctor_id']}) paused stable patient "
                    f"{res['paused_patient_id']} and was reassigned to EMERGENCY {emergency_patient_id}."
                ),
            }

    # No safe automatic interruption possible -> keep at #1 in queue & alert staff immediately
    with get_connection(db_path) as conn:
        conn.execute(
            """
            UPDATE patients
            SET needs_reassessment = 1,
                queue_position_reason = ?,
                queue_updated_at = ?
            WHERE patient_id = ?
            """,
            (
                "All 4 doctors are busy on critical/urgent/uncertain cases — immediate staff review required (no auto-interruption).",
                now_iso(),
                emergency_patient_id,
            ),
        )
    return {
        "ok": True,
        "action": "needs_staff_review",
        "safe_candidates": state["safe_candidates"],
        "protected": state["protected"],
        "message": (
            "No ongoing assessment could be safely auto-interrupted (all busy doctors are reviewing "
            "critical, urgent, or unverified patients). Emergency remains pinned at #1 and flagged for immediate staff review."
        ),
    }


def assign_patient_to_doctor(
    doctor_id: str,
    patient_id: str,
    actor: str = "Staff User",
    notes: str | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Atomically assign one eligible patient to one available doctor."""
    init_db(db_path)
    ts = now_iso()
    with get_connection(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE;")
        doc = conn.execute("SELECT * FROM doctors WHERE doctor_id = ?", (doctor_id,)).fetchone()
        if not doc:
            return {"ok": False, "error": f"Doctor {doctor_id} not found."}
        if doc["availability_status"] == DOCTOR_BUSY or doc["current_patient_id"]:
            return {
                "ok": False,
                "error": f"{doc['name']} is currently BUSY reviewing {doc['current_patient_id']}. Complete or release first.",
            }

        pat = conn.execute("SELECT * FROM patients WHERE patient_id = ?", (patient_id,)).fetchone()
        if not pat:
            return {"ok": False, "error": f"Patient {patient_id} not found."}
        if pat["current_review_status"] == PRIORITY_REVIEWED:
            return {"ok": False, "error": f"Patient {patient_id} is already marked REVIEW COMPLETED."}
        if pat["assigned_doctor_id"]:
            return {
                "ok": False,
                "error": f"Patient {patient_id} is already assigned to {pat['assigned_doctor_id']}.",
            }

        conn.execute(
            """
            UPDATE doctors
            SET availability_status = ?,
                current_patient_id = ?,
                review_start_time = ?,
                review_completion_status = 'In Progress',
                updated_at = ?
            WHERE doctor_id = ?
            """,
            (DOCTOR_BUSY, patient_id, ts, ts, doctor_id),
        )
        was_paused = pat["workflow_status"] == WORKFLOW_PAUSED
        conn.execute(
            """
            UPDATE patients
            SET assigned_doctor_id = ?,
                workflow_status = ?,
                paused_from_doctor_id = NULL,
                pause_reason = NULL,
                paused_at = NULL,
                queue_position_reason = ?,
                queue_updated_at = ?,
                updated_at = ?
            WHERE patient_id = ?
            """,
            (
                doctor_id,
                WORKFLOW_UNDER_REVIEW,
                (
                    f"Resumed assessment with {doc['name']} ({doctor_id})."
                    if was_paused
                    else f"Assigned to {doc['name']} ({doctor_id}) for active review."
                ),
                ts,
                ts,
                patient_id,
            ),
        )
        conn.execute(
            """
            INSERT INTO doctor_assignments (
                doctor_id, patient_id, assigned_at, completed_at, status, notes, assigned_by
            )
            VALUES (?, ?, ?, NULL, 'ACTIVE', ?, ?)
            """,
            (doctor_id, patient_id, ts, (notes or "").strip() or ("Resumed paused assessment." if was_paused else None), actor or "Staff User"),
        )

    log_event(
        event_type=EVENT_ASSESSMENT_RESUMED if was_paused else EVENT_DOCTOR_ASSIGNED,
        actor=actor or "Staff User",
        patient_id=patient_id,
        previous_value=pat["workflow_status"] or WORKFLOW_WAITING,
        new_value=f"{WORKFLOW_UNDER_REVIEW} ({doctor_id})",
        reason=notes or (f"Resumed paused assessment with {doc['name']}." if was_paused else f"Assigned to {doc['name']}."),
        timestamp=ts,
        db_path=db_path,
    )
    return {"ok": True, "error": None, "doctor_id": doctor_id, "patient_id": patient_id, "resumed": was_paused}


def assign_next_eligible_patient(
    doctor_id: str,
    actor: str = "Triage Coordinator",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Find and atomically assign the next eligible patient to the specified doctor."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        next_pat = _eligible_next_patient_row(conn)
    if not next_pat:
        return {"ok": False, "error": "No unassigned patients are currently waiting for review."}
    return assign_patient_to_doctor(
        doctor_id=doctor_id,
        patient_id=next_pat["patient_id"],
        actor=actor,
        notes="Assigned next highest-priority eligible patient.",
        db_path=db_path,
    )


def auto_fill_available_doctors(
    actor: str = "Auto-Assign Engine",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Assign eligible patients to every currently AVAILABLE doctor in priority order."""
    docs = [d for d in get_doctors(db_path=db_path) if d["availability_status"] == DOCTOR_AVAILABLE]
    assigned: list[tuple[str, str]] = []
    for d in docs:
        res = assign_next_eligible_patient(d["doctor_id"], actor=actor, db_path=db_path)
        if res["ok"]:
            assigned.append((d["doctor_id"], res["patient_id"]))
        else:
            break
    return {"assigned_count": len(assigned), "assignments": assigned}


def complete_doctor_review(
    doctor_id: str,
    actor: str | None = None,
    notes: str | None = None,
    auto_assign_next: bool = False,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Complete a doctor's active patient review, freeing the doctor."""
    init_db(db_path)
    ts = now_iso()
    with get_connection(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE;")
        doc = conn.execute("SELECT * FROM doctors WHERE doctor_id = ?", (doctor_id,)).fetchone()
        if not doc:
            return {"ok": False, "error": f"Doctor {doctor_id} not found."}
        pid = doc["current_patient_id"]
        if not pid:
            return {"ok": False, "error": f"{doc['name']} has no active patient assigned."}

        conn.execute(
            """
            UPDATE doctors
            SET availability_status = ?,
                current_patient_id = NULL,
                review_start_time = NULL,
                review_completion_status = ?,
                reviews_completed = reviews_completed + 1,
                updated_at = ?
            WHERE doctor_id = ?
            """,
            (DOCTOR_AVAILABLE, f"Completed {pid}", ts, doctor_id),
        )
        conn.execute(
            """
            UPDATE patients
            SET current_review_status = ?,
                priority_rank = ?,
                workflow_status = ?,
                assigned_doctor_id = NULL,
                needs_reassessment = 0,
                queue_position_reason = ?,
                queue_updated_at = ?,
                updated_at = ?
            WHERE patient_id = ?
            """,
            (
                PRIORITY_REVIEWED,
                PRIORITY_RANK[PRIORITY_REVIEWED],
                WORKFLOW_COMPLETED,
                f"Review completed by {doc['name']} ({doctor_id}).",
                ts,
                ts,
                pid,
            ),
        )
        conn.execute(
            """
            UPDATE doctor_assignments
            SET status = 'COMPLETED', completed_at = ?, notes = COALESCE(?, notes)
            WHERE doctor_id = ? AND patient_id = ? AND status = 'ACTIVE'
            """,
            (ts, (notes or "").strip() or None, doctor_id, pid),
        )

    log_event(
        event_type=EVENT_REVIEW_COMPLETED,
        actor=actor or doc["name"],
        patient_id=pid,
        previous_value=f"{WORKFLOW_UNDER_REVIEW} ({doctor_id})",
        new_value=WORKFLOW_COMPLETED,
        reason=notes or f"Clinical review completed by {doc['name']}.",
        timestamp=ts,
        db_path=db_path,
    )

    next_assignment = None
    if auto_assign_next:
        nxt = assign_next_eligible_patient(doctor_id, actor="Auto-Assign Engine", db_path=db_path)
        if nxt["ok"]:
            next_assignment = nxt["patient_id"]

    return {"ok": True, "error": None, "completed_patient_id": pid, "next_assigned": next_assignment}


def release_doctor_assignment(
    doctor_id: str,
    actor: str = "Staff User",
    reason: str | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Release an active patient back into the waiting queue and free the doctor."""
    init_db(db_path)
    ts = now_iso()
    with get_connection(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE;")
        doc = conn.execute("SELECT * FROM doctors WHERE doctor_id = ?", (doctor_id,)).fetchone()
        if not doc:
            return {"ok": False, "error": f"Doctor {doctor_id} not found."}
        pid = doc["current_patient_id"]
        if not pid:
            return {"ok": False, "error": f"{doc['name']} has no active patient to release."}

        pat = conn.execute("SELECT * FROM patients WHERE patient_id = ?", (pid,)).fetchone()
        if pat:
            if pat["is_emergency"] or pat["current_review_status"] == PRIORITY_EMERGENCY:
                restore_status = WORKFLOW_EMERGENCY
            elif pat["review_required"]:
                restore_status = WORKFLOW_REVIEW_REQUIRED
            else:
                restore_status = WORKFLOW_WAITING
            conn.execute(
                """
                UPDATE patients
                SET assigned_doctor_id = NULL,
                    workflow_status = ?,
                    queue_position_reason = ?,
                    queue_updated_at = ?,
                    updated_at = ?
                WHERE patient_id = ?
                """,
                (
                    restore_status,
                    f"Released from {doc['name']} ({doctor_id}): {reason or 'returned to queue'}.",
                    ts,
                    ts,
                    pid,
                ),
            )
        else:
            restore_status = WORKFLOW_WAITING

        conn.execute(
            """
            UPDATE doctors
            SET availability_status = ?,
                current_patient_id = NULL,
                review_start_time = NULL,
                review_completion_status = 'Released',
                updated_at = ?
            WHERE doctor_id = ?
            """,
            (DOCTOR_AVAILABLE, ts, doctor_id),
        )
        conn.execute(
            """
            UPDATE doctor_assignments
            SET status = 'RELEASED', completed_at = ?, notes = COALESCE(?, notes)
            WHERE doctor_id = ? AND patient_id = ? AND status = 'ACTIVE'
            """,
            (ts, (reason or "").strip() or None, doctor_id, pid),
        )

    log_event(
        event_type=EVENT_DOCTOR_RELEASED,
        actor=actor or "Staff User",
        patient_id=pid,
        previous_value=f"{WORKFLOW_UNDER_REVIEW} ({doctor_id})",
        new_value=restore_status,
        reason=reason or f"Assignment released from {doc['name']}.",
        timestamp=ts,
        db_path=db_path,
    )
    return {"ok": True, "error": None, "released_patient_id": pid, "restored_status": restore_status}


def get_assignment_history(limit: int = 100, db_path: Path | str | None = None) -> list[dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT a.*, d.name AS doctor_name, p.name_or_identifier AS patient_name
            FROM doctor_assignments a
            LEFT JOIN doctors d ON d.doctor_id = a.doctor_id
            LEFT JOIN patients p ON p.patient_id = a.patient_id
            ORDER BY a.assignment_id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def release_deleted_patient_doctors(conn, patient_id: str, ts: str) -> None:
    """Ensure any doctor assigned to a deleted patient is cleanly freed inside the same transaction."""
    conn.execute(
        """
        UPDATE doctors
        SET availability_status = ?,
            current_patient_id = NULL,
            review_start_time = NULL,
            review_completion_status = 'Patient Removed',
            updated_at = ?
        WHERE current_patient_id = ?
        """,
        (DOCTOR_AVAILABLE, ts, patient_id),
    )
