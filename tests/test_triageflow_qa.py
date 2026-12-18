"""Comprehensive automated QA test suite for TriageFlow AI.

Covers:
1. Functional workflows (registration, emergency intake, triage engine, queue,
   reassessment, staff override, mark reviewed, audit logs, demo load/reset, search/filter).
2. Edge cases (empty/missing fields, negative/unrealistic vitals, malformed/failed
   Gemini responses, timeouts/rate limits, multiple consecutive emergencies,
   reset on empty DB, repeated resets, rapid updates).
3. Data integrity (unique IDs, no orphaned rows, vital history preserved,
   dashboard metrics match DB counts, emergency priority never downgraded,
   persistence across re-connection).
4. Safety invariants (missing values never treated as normal, staff override
   precedence, emergency priority pinned above all sort modes).
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from audit_service import get_audit_logs, get_recent_overrides
from config import (
    EVENT_AI_FAILED,
    EVENT_AI_SUCCESS,
    EVENT_EMERGENCY_REGISTERED,
    EVENT_MARKED_REVIEWED,
    EVENT_REASSESSED,
    EVENT_REGISTERED,
    EVENT_STAFF_OVERRIDE,
    PRIORITY_AWAITING_INFO,
    PRIORITY_EMERGENCY,
    PRIORITY_IMMEDIATE,
    PRIORITY_RANK,
    PRIORITY_REVIEWED,
    PRIORITY_STANDARD,
    PRIORITY_URGENT,
)
from database import get_connection, init_db
from gemini_service import analyze_patient_with_gemini
from patient_service import (
    clear_all_data,
    flag_patient_for_reassessment,
    generate_next_patient_id,
    get_dashboard_metrics,
    get_patient,
    get_patient_assessments,
    get_queue_patients,
    get_vital_history,
    mark_patient_reviewed,
    override_patient_priority,
    reassess_patient,
    register_emergency_patient,
    register_patient,
    retry_ai_analysis,
)
from triage_engine import evaluate_patient_rules, resolve_effective_priority
from utils.sample_data import load_demo_patients, reset_demo_scenario
from utils.validators import parse_blood_pressure, validate_gemini_analysis_payload, validate_patient_input


class FakeModels:
    def __init__(self, text: str | None = None, error: Exception | None = None):
        self._text = text
        self._error = error

    def generate_content(self, **kwargs):
        if self._error is not None:
            raise self._error
        return SimpleNamespace(text=self._text)


def make_fake_client(text: str | None = None, error: Exception | None = None):
    return SimpleNamespace(models=FakeModels(text=text, error=error))


VALID_GEMINI_JSON = json.dumps(
    {
        "patient_id": "P-001",
        "complaint_summary": "Reported chest pain with elevated heart rate.",
        "reported_symptoms": ["chest pain", "sweating"],
        "potential_warning_signs": ["chest pain with tachycardia"],
        "missing_information": ["Allergies"],
        "contradictory_information": [],
        "review_flags": ["Immediate staff review flagged"],
        "review_explanation": "Reported chest pain meets configured review criteria.",
        "uncertainty": "Further clinical assessment by qualified staff is required.",
        "requires_staff_review": True,
    }
)


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db = tmp_path / "qa_triageflow.db"
    init_db(db)
    return db


# ---------------------------------------------------------------------------
# 1. Input Validation & Edge Cases
# ---------------------------------------------------------------------------
def test_validate_empty_patient_allowed_and_missing_not_normal(temp_db: Path):
    res = register_patient({}, run_ai=False, db_path=temp_db)
    assert res["ok"] is True
    p = res["patient"]
    assert p["current_review_priority"] == PRIORITY_AWAITING_INFO
    assert p["heart_rate"] is None
    assert p["spo2"] is None
    assert p["blood_pressure"] is None
    assert "Primary Complaint" in p["missing_information"]
    assert "Heart Rate" in p["missing_information"]
    assert "Oxygen Saturation (SpO2)" in p["missing_information"]


@pytest.mark.parametrize(
    "bad_payload,expected_substr",
    [
        ({"age": -5}, "Age must be between"),
        ({"age": 150}, "Age must be between"),
        ({"age": 25.5}, "Age must be a whole number"),
        ({"age": "abc"}, "Age must be a valid number"),
        ({"pain_severity": 11}, "Pain severity must be between"),
        ({"pain_severity": -1}, "Pain severity must be between"),
        ({"heart_rate": 5}, "Heart rate must be between"),
        ({"heart_rate": 400}, "Heart rate must be between"),
        ({"spo2": 105}, "SpO2"),
        ({"spo2": 10}, "SpO2"),
        ({"respiratory_rate": 2}, "Respiratory rate"),
        ({"temperature": 50}, "Body temperature"),
        ({"temperature": 20}, "Body temperature"),
        ({"blood_pressure": "120"}, "SYS/DIA"),
        ({"blood_pressure": "80/120"}, "Diastolic BP must be lower than systolic BP"),
        ({"blood_pressure": "500/80"}, "Systolic BP must be between"),
    ],
)
def test_validate_invalid_and_unrealistic_inputs(bad_payload, expected_substr):
    _, errors = validate_patient_input(bad_payload)
    assert any(expected_substr.lower() in e.lower() for e in errors), f"Expected '{expected_substr}' in {errors}"


def test_parse_blood_pressure_valid():
    sys_bp, dia_bp, err = parse_blood_pressure(" 128 / 82 ")
    assert (sys_bp, dia_bp, err) == (128, 82, None)


def test_register_rejects_invalid_vitals_without_saving(temp_db: Path):
    res = register_patient({"complaint": "Headache", "spo2": 150, "age": -2}, run_ai=False, db_path=temp_db)
    assert res["ok"] is False
    assert len(res["errors"]) == 2
    assert get_dashboard_metrics(db_path=temp_db)["total_patients"] == 0


# ---------------------------------------------------------------------------
# 2. Normal Registration, Unique IDs, Complete vs Incomplete
# ---------------------------------------------------------------------------
def test_unique_sequential_patient_ids(temp_db: Path):
    ids = []
    for i in range(5):
        r = register_patient({"name_or_identifier": f"Pt {i}", "complaint": "Minor cut"}, run_ai=False, db_path=temp_db)
        assert r["ok"]
        ids.append(r["patient"]["patient_id"])
    assert ids == ["P-001", "P-002", "P-003", "P-004", "P-005"]
    assert len(set(ids)) == 5


def test_complete_patient_registration_and_standard_priority(temp_db: Path):
    res = register_patient(
        {
            "name_or_identifier": "Stable Demo",
            "age": 30,
            "sex": "Female",
            "complaint": "Mild wrist sprain",
            "symptoms": "Minor soreness",
            "symptom_onset": "2 hours ago",
            "pain_severity": 3,
            "heart_rate": 74,
            "blood_pressure": "118/76",
            "spo2": 99,
            "respiratory_rate": 15,
            "temperature": 36.8,
        },
        run_ai=True,
        gemini_client_override=make_fake_client(text=VALID_GEMINI_JSON),
        db_path=temp_db,
    )
    assert res["ok"]
    p = res["patient"]
    assert p["current_review_priority"] == PRIORITY_STANDARD
    assert p["ai_status"] == "completed"
    assert len(get_patient_assessments(p["patient_id"], db_path=temp_db)) == 1
    logs = get_audit_logs(patient_id=p["patient_id"], db_path=temp_db)
    event_types = {l["event_type"] for l in logs}
    assert {EVENT_REGISTERED, EVENT_AI_SUCCESS}.issubset(event_types)


def test_duplicate_demo_load_does_not_duplicate_records(temp_db: Path):
    first = load_demo_patients(db_path=temp_db)
    second = load_demo_patients(db_path=temp_db)
    assert first["loaded"] == 40
    assert second["loaded"] == 0 and second["skipped"] == 40
    assert get_dashboard_metrics(db_path=temp_db)["total_patients"] == 40


# ---------------------------------------------------------------------------
# 3. Gemini Integration, Malformed Output, Failure / Timeout / Rate Limit
# ---------------------------------------------------------------------------
def test_gemini_markdown_fenced_json_parsed(temp_db: Path):
    fenced = f"```json\n{VALID_GEMINI_JSON}\n```"
    res = analyze_patient_with_gemini(
        {"patient_id": "P-001", "complaint": "Chest pain"},
        client_override=make_fake_client(text=fenced),
    )
    assert res["ok"] is True
    assert res["analysis"]["requires_staff_review"] is True


@pytest.mark.parametrize(
    "raw_text,error_obj,expected_fragment",
    [
        ("", None, "empty response"),
        ("   ", None, "empty response"),
        ("NOT JSON {{{", None, "invalid json"),
        ('{"foo": "bar"}', None, "missing both complaint_summary"),
        ("[]", None, "not a json object"),
        (None, RuntimeError("429 RESOURCE_EXHAUSTED"), "rate limit"),
        (None, RuntimeError("503 UNAVAILABLE high demand"), "temporarily busy"),
        (None, TimeoutError("request deadline exceeded"), "timed out"),
        (None, RuntimeError("Invalid API_KEY provided"), "authentication"),
        (None, ConnectionError("Network unreachable"), "network"),
    ],
)
def test_gemini_failures_never_fabricate_or_corrupt(temp_db: Path, raw_text, error_obj, expected_fragment):
    client = make_fake_client(text=raw_text, error=error_obj)
    res = register_patient(
        {
            "name_or_identifier": "AI Fail Case",
            "age": 44,
            "complaint": "Moderate fever",
            "heart_rate": 112,
            "blood_pressure": "120/80",
            "spo2": 96,
            "respiratory_rate": 20,
            "temperature": 38.6,
            "pain_severity": 4,
            "symptom_onset": "1 day",
        },
        run_ai=True,
        gemini_client_override=client,
        db_path=temp_db,
    )
    assert res["ok"] is True
    assert res["patient"]["current_review_priority"] == PRIORITY_URGENT
    assert res["patient"]["ai_status"] == "failed"
    assert res["ai_result"]["ok"] is False
    assert res["ai_result"]["analysis"] is None
    assert expected_fragment in res["ai_result"]["error"].lower()

    fail_logs = get_audit_logs(patient_id=res["patient"]["patient_id"], event_type=EVENT_AI_FAILED, db_path=temp_db)
    assert len(fail_logs) == 1


def test_retry_ai_analysis_updates_status(temp_db: Path):
    res = register_patient(
        {"name_or_identifier": "Retry Case", "complaint": "Sore throat"},
        run_ai=True,
        gemini_client_override=make_fake_client(error=RuntimeError("timeout")),
        db_path=temp_db,
    )
    pid = res["patient"]["patient_id"]
    assert res["patient"]["ai_status"] == "failed"

    retry = retry_ai_analysis(
        pid,
        actor="Dr. QA",
        gemini_client_override=make_fake_client(text=VALID_GEMINI_JSON),
        db_path=temp_db,
    )
    assert retry["ok"] is True
    assert get_patient(pid, db_path=temp_db)["ai_status"] == "completed"


# ---------------------------------------------------------------------------
# 4. Emergency Registration & Absolute Top Priority
# ---------------------------------------------------------------------------
def test_emergency_registration_validation(temp_db: Path):
    r_empty = register_emergency_patient("", "", "", db_path=temp_db)
    assert r_empty["ok"] is False
    assert len(r_empty["errors"]) == 2

    r_bad_age = register_emergency_patient("John", "-3", "Collapse", db_path=temp_db)
    assert r_bad_age["ok"] is False
    assert any("Age" in e for e in r_bad_age["errors"])


def test_multiple_emergencies_always_on_top_without_gemini(temp_db: Path):
    load_demo_patients(db_path=temp_db)
    e1 = register_emergency_patient("Emerg One", 55, "Cardiac arrest", "EMS arrival", db_path=temp_db)
    e2 = register_emergency_patient("Emerg Two", None, "Severe bleeding", None, db_path=temp_db)
    assert e1["ok"] and e2["ok"]
    id1, id2 = e1["patient"]["patient_id"], e2["patient"]["patient_id"]
    assert id1 != id2
    assert e1["patient"]["ai_status"] == "skipped"
    assert e2["patient"]["ai_status"] == "skipped"

    for sort_mode in ["Priority", "Arrival Time (Oldest)", "Arrival Time (Newest)"]:
        queue = get_queue_patients(sort_by=sort_mode, db_path=temp_db)
        assert {queue[0]["patient_id"], queue[1]["patient_id"]} == {id1, id2}
        assert queue[0]["current_review_status"] == PRIORITY_EMERGENCY
        assert queue[1]["current_review_status"] == PRIORITY_EMERGENCY


def test_emergency_cannot_be_downgraded_by_reassessment_or_ai(temp_db: Path):
    em = register_emergency_patient("Critical Case", 48, "Unresponsive", db_path=temp_db)
    pid = em["patient"]["patient_id"]

    re = reassess_patient(
        pid,
        {
            "complaint": "Feels fine now",
            "heart_rate": 70,
            "blood_pressure": "120/80",
            "spo2": 99,
            "respiratory_rate": 14,
            "temperature": 36.7,
            "pain_severity": 0,
        },
        notes="Normal repeat vitals",
        run_ai=True,
        gemini_client_override=make_fake_client(text=VALID_GEMINI_JSON),
        db_path=temp_db,
    )
    assert re["ok"] is True
    assert re["patient"]["current_review_priority"] == PRIORITY_EMERGENCY
    assert re["patient"]["current_review_status"] == PRIORITY_EMERGENCY
    assert re["patient"]["priority_rank"] == PRIORITY_RANK[PRIORITY_EMERGENCY] == 0

    em_logs = get_audit_logs(patient_id=pid, event_type=EVENT_EMERGENCY_REGISTERED, db_path=temp_db)
    assert len(em_logs) == 1


# ---------------------------------------------------------------------------
# 5. Reassessment, Staff Override, Mark Reviewed, Audit & Search/Filter
# ---------------------------------------------------------------------------
def test_reassessment_preserves_history_and_escalates(temp_db: Path):
    load_demo_patients(db_path=temp_db)
    r1 = reassess_patient(
        "P-027",
        {"spo2": 86, "heart_rate": 135, "symptoms": "Severe shortness of breath"},
        notes="Sudden worsening",
        run_ai=False,
        db_path=temp_db,
    )
    assert r1["ok"] and r1["escalated"]
    assert r1["new_status"] == PRIORITY_IMMEDIATE

    # Second rapid reassessment preserves both prior snapshots
    r2 = reassess_patient(
        "P-027",
        {"spo2": 91, "heart_rate": 122},
        notes="Oxygen applied",
        run_ai=False,
        db_path=temp_db,
    )
    assert r2["ok"]
    hist = get_vital_history("P-027", db_path=temp_db)
    assert len(hist) == 2
    assert len(get_audit_logs(patient_id="P-027", event_type=EVENT_REASSESSED, db_path=temp_db)) == 2


def test_staff_override_requires_reason_and_prevents_silent_downgrade(temp_db: Path):
    load_demo_patients(db_path=temp_db)
    bad = override_patient_priority("P-021", PRIORITY_URGENT, "   ", actor="Dr. A", db_path=temp_db)
    assert bad["ok"] is False

    ok = override_patient_priority("P-021", PRIORITY_URGENT, "Clinical intuition", actor="Dr. A", db_path=temp_db)
    assert ok["ok"] and ok["patient"]["staff_override"] is True

    # Normal reassessment must NOT downgrade staff override
    re = reassess_patient("P-021", {"spo2": 99, "heart_rate": 70}, run_ai=False, db_path=temp_db)
    assert re["patient"]["current_review_status"] == PRIORITY_URGENT

    ov = get_recent_overrides(limit=5, db_path=temp_db)
    assert len(ov) == 1 and ov[0]["patient_id"] == "P-021"


def test_mark_reviewed_and_flag_reassessment(temp_db: Path):
    load_demo_patients(db_path=temp_db)
    mk = mark_patient_reviewed("P-022", actor="Dr. B", db_path=temp_db)
    assert mk["ok"] and mk["patient"]["current_review_status"] == PRIORITY_REVIEWED
    assert len(get_audit_logs(patient_id="P-022", event_type=EVENT_MARKED_REVIEWED, db_path=temp_db)) == 1

    # Worsening after Reviewed must set needs_reassessment flag
    re = reassess_patient("P-022", {"spo2": 85}, run_ai=False, db_path=temp_db)
    assert re["patient"]["needs_reassessment"] is True

    # Manual flag helper works too
    fl = flag_patient_for_reassessment("P-023", actor="Nurse C", db_path=temp_db)
    assert fl["ok"] and fl["patient"]["needs_reassessment"] is True


def test_queue_search_and_filters(temp_db: Path):
    load_demo_patients(db_path=temp_db)
    register_emergency_patient("Alpha Trauma", 40, "Severe trauma", db_path=temp_db)
    assert len(get_queue_patients(search_id="P-041", db_path=temp_db)) == 1
    assert len(get_queue_patients(search_complaint="chest pain", db_path=temp_db)) >= 1
    assert all(
        p["current_review_status"] == PRIORITY_EMERGENCY
        for p in get_queue_patients(status_filter=PRIORITY_EMERGENCY, db_path=temp_db)
    )
    assert all(
        len(p["missing_information"]) > 0
        for p in get_queue_patients(warning_filter="Missing Info", db_path=temp_db)
    )


# ---------------------------------------------------------------------------
# 6. Reset Edge Cases, Dashboard Accuracy & Persistence
# ---------------------------------------------------------------------------
def test_reset_on_empty_and_repeated_resets(temp_db: Path):
    # Clear empty DB must succeed safely
    assert clear_all_data(db_path=temp_db) == 0
    assert get_dashboard_metrics(db_path=temp_db)["total_patients"] == 0

    # Reset twice in a row must leave exactly 40 patients and zero orphans
    reset_demo_scenario(db_path=temp_db)
    register_emergency_patient("Temp Emerg", 29, "Anaphylaxis", db_path=temp_db)
    res2 = reset_demo_scenario(db_path=temp_db)
    assert res2["cleared"] == 41 and res2["loaded"] == 40

    metrics = get_dashboard_metrics(db_path=temp_db)
    assert metrics["total_patients"] == 40
    assert metrics["emergency_count"] == 0
    assert metrics["surge_active"] is True

    # Clear all and verify every patient-scoped table is completely empty
    clear_all_data(db_path=temp_db)
    with get_connection(temp_db) as conn:
        for table in ("patients", "patient_assessments", "vital_history"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_dashboard_metrics_match_raw_sql_counts(temp_db: Path):
    load_demo_patients(db_path=temp_db)
    register_emergency_patient("Metric Check", 50, "Chest pain", db_path=temp_db)
    mark_patient_reviewed("P-030", db_path=temp_db)
    override_patient_priority("P-031", PRIORITY_URGENT, "Check", db_path=temp_db)

    metrics = get_dashboard_metrics(db_path=temp_db)
    with get_connection(temp_db) as conn:
        total_sql = conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
        reviewed_sql = conn.execute(
            "SELECT COUNT(*) FROM patients WHERE current_review_status = ?", (PRIORITY_REVIEWED,)
        ).fetchone()[0]
        em_sql = conn.execute(
            "SELECT COUNT(*) FROM patients WHERE current_review_status = ?", (PRIORITY_EMERGENCY,)
        ).fetchone()[0]
        ov_sql = conn.execute("SELECT COUNT(*) FROM patients WHERE staff_override = 1").fetchone()[0]

    assert metrics["total_patients"] == total_sql == 41
    assert metrics["reviewed"] == reviewed_sql == 1
    assert metrics["emergency_count"] == em_sql == 1
    assert metrics["overridden"] == ov_sql == 1
    assert metrics["awaiting_review"] == total_sql - reviewed_sql == 40


def test_persistence_across_fresh_connection(temp_db: Path):
    em = register_emergency_patient("Persist Case", 63, "Stroke symptoms", "Urgent", db_path=temp_db)
    pid = em["patient"]["patient_id"]
    # Simulate restart by opening raw SQLite connection
    conn = sqlite3.connect(str(temp_db))
    row = conn.execute(
        "SELECT current_review_priority, current_review_status, priority_rank, is_emergency FROM patients WHERE patient_id = ?",
        (pid,),
    ).fetchone()
    conn.close()
    assert row == (PRIORITY_EMERGENCY, PRIORITY_EMERGENCY, 0, 1)


def test_emergency_marked_reviewed_still_tracks_priority():
    em_patient = {
        "patient_id": "P-099",
        "is_emergency": True,
        "current_review_priority": PRIORITY_EMERGENCY,
        "current_review_status": PRIORITY_REVIEWED,
    }
    rule_res = evaluate_patient_rules({"complaint": "minor scrape"})
    eff_pri, eff_status, rank, _, _ = resolve_effective_priority(em_patient, rule_res, is_reassessment=True)
    assert eff_pri == PRIORITY_EMERGENCY
    assert eff_status == PRIORITY_REVIEWED
    assert rank == PRIORITY_RANK[PRIORITY_REVIEWED]


def test_delete_individual_patient_cascades_and_logs(temp_db: Path):
    from config import EVENT_PATIENT_DELETED
    from patient_service import delete_patient

    em = register_emergency_patient("Delete Me", 40, "Test emergency", db_path=temp_db)
    pid = em["patient"]["patient_id"]
    reassess_patient(pid, {"spo2": 95}, notes="Snapshot before delete", run_ai=False, db_path=temp_db)

    # Confirm deleting missing ID returns error cleanly
    missing = delete_patient("P-999", db_path=temp_db)
    assert missing["ok"] is False

    res = delete_patient(pid, actor="Dr. QA", reason="Duplicate entry", db_path=temp_db)
    assert res["ok"] is True
    assert get_patient(pid, db_path=temp_db) is None
    assert get_vital_history(pid, db_path=temp_db) == []
    assert get_patient_assessments(pid, db_path=temp_db) == []

    del_logs = get_audit_logs(patient_id=pid, event_type=EVENT_PATIENT_DELETED, db_path=temp_db)
    assert len(del_logs) == 1
    assert del_logs[0]["reason"] == "Duplicate entry"


def test_multiple_synthetic_datasets_append_and_replace(temp_db: Path):
    from utils.sample_data import DEMO_DATASETS, load_named_dataset

    r1 = load_named_dataset("mass_casualty", replace_existing=False, db_path=temp_db)
    assert r1["loaded"] == DEMO_DATASETS["mass_casualty"]["count"]

    r2 = load_named_dataset("respiratory_rush", replace_existing=False, db_path=temp_db)
    assert r2["loaded"] == DEMO_DATASETS["respiratory_rush"]["count"]
    assert get_dashboard_metrics(db_path=temp_db)["total_patients"] == r1["loaded"] + r2["loaded"]

    # Re-appending same dataset skips duplicates
    r2_dup = load_named_dataset("respiratory_rush", replace_existing=False, db_path=temp_db)
    assert r2_dup["loaded"] == 0 and r2_dup["skipped"] == r2["loaded"]

    # Replacing clears previous records and loads selected dataset cleanly
    r3 = load_named_dataset("incomplete_stress", replace_existing=True, db_path=temp_db)
    assert r3["cleared"] == r1["loaded"] + r2["loaded"]
    assert r3["loaded"] == DEMO_DATASETS["incomplete_stress"]["count"]
    assert get_dashboard_metrics(db_path=temp_db)["total_patients"] == r3["loaded"]

