"""SQLite persistence layer for CarePriority.

Uses parameterized queries throughout and stores:
- patients: live patient intake records, vitals, review status, and overrides
- patient_assessments: AI and rule-based assessment snapshots
- vital_history: preserved previous/updated vitals on reassessment
- audit_logs: immutable event history for every workflow action
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from config import DB_PATH, DEFAULT_DOCTORS, SURGE_THRESHOLD_PER_HOUR


def get_db_path(db_path: Path | str | None = None) -> Path:
    path = Path(db_path) if db_path is not None else Path(DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def get_connection(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    path = get_db_path(db_path)
    conn = sqlite3.connect(str(path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | str | None = None) -> None:
    """Create tables and indexes if they do not exist."""
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS patients (
                patient_id TEXT PRIMARY KEY,
                name_or_identifier TEXT,
                age INTEGER,
                sex TEXT,
                arrival_time TEXT NOT NULL,
                complaint TEXT,
                symptoms TEXT,
                symptom_onset TEXT,
                pain_severity INTEGER,
                heart_rate REAL,
                blood_pressure TEXT,
                spo2 REAL,
                respiratory_rate REAL,
                temperature REAL,
                medical_history TEXT,
                existing_conditions TEXT,
                allergies TEXT,
                medications TEXT,
                additional_notes TEXT,
                current_review_priority TEXT NOT NULL,
                current_review_status TEXT NOT NULL,
                priority_rank INTEGER NOT NULL DEFAULT 4,
                staff_override INTEGER NOT NULL DEFAULT 0,
                staff_assigned_priority TEXT,
                override_reason TEXT,
                override_actor TEXT,
                warning_flags_json TEXT NOT NULL DEFAULT '[]',
                missing_info_json TEXT NOT NULL DEFAULT '[]',
                ai_status TEXT NOT NULL DEFAULT 'pending',
                needs_reassessment INTEGER NOT NULL DEFAULT 0,
                is_demo INTEGER NOT NULL DEFAULT 0,
                is_emergency INTEGER NOT NULL DEFAULT 0,
                review_required INTEGER NOT NULL DEFAULT 0,
                missing_explanation TEXT,
                assigned_doctor_id TEXT,
                workflow_status TEXT NOT NULL DEFAULT 'WAITING',
                queue_position_reason TEXT,
                queue_updated_at TEXT,
                paused_from_doctor_id TEXT,
                pause_reason TEXT,
                paused_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                last_reassessment_at TEXT
            );

            CREATE TABLE IF NOT EXISTS doctors (
                doctor_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                specialty TEXT NOT NULL DEFAULT 'Emergency Medicine',
                availability_status TEXT NOT NULL DEFAULT 'AVAILABLE',
                current_patient_id TEXT,
                review_start_time TEXT,
                review_completion_status TEXT NOT NULL DEFAULT 'Idle',
                reviews_completed INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS doctor_assignments (
                assignment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                doctor_id TEXT NOT NULL,
                patient_id TEXT NOT NULL,
                assigned_at TEXT NOT NULL,
                completed_at TEXT,
                status TEXT NOT NULL DEFAULT 'ACTIVE',
                notes TEXT,
                assigned_by TEXT NOT NULL DEFAULT 'Staff User',
                FOREIGN KEY (doctor_id) REFERENCES doctors (doctor_id) ON DELETE CASCADE,
                FOREIGN KEY (patient_id) REFERENCES patients (patient_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS app_settings (
                setting_key TEXT PRIMARY KEY,
                setting_value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS patient_assessments (
                assessment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id TEXT NOT NULL,
                assessment_type TEXT NOT NULL,
                ai_status TEXT NOT NULL,
                ai_analysis_json TEXT,
                warning_flags TEXT NOT NULL DEFAULT '[]',
                missing_information TEXT NOT NULL DEFAULT '[]',
                review_explanation TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (patient_id) REFERENCES patients (patient_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS vital_history (
                history_id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id TEXT NOT NULL,
                previous_vitals TEXT NOT NULL,
                updated_vitals TEXT NOT NULL,
                symptoms_update TEXT,
                notes TEXT,
                actor TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (patient_id) REFERENCES patients (patient_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id TEXT,
                event_type TEXT NOT NULL,
                previous_value TEXT,
                new_value TEXT,
                reason TEXT,
                actor TEXT NOT NULL,
                timestamp TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_patients_queue
                ON patients (priority_rank ASC, arrival_time ASC);
            CREATE INDEX IF NOT EXISTS idx_patients_status
                ON patients (current_review_status);
            CREATE INDEX IF NOT EXISTS idx_patients_arrival
                ON patients (arrival_time);
            CREATE INDEX IF NOT EXISTS idx_assessments_patient
                ON patient_assessments (patient_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_vital_history_patient
                ON vital_history (patient_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_audit_patient
                ON audit_logs (patient_id);
            CREATE INDEX IF NOT EXISTS idx_audit_event_type
                ON audit_logs (event_type);
            CREATE INDEX IF NOT EXISTS idx_audit_timestamp
                ON audit_logs (timestamp DESC);
            """
        )

        # Safe schema migration for existing SQLite databases
        cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(patients)").fetchall()
        }
        migrations = [
            ("is_emergency", "ALTER TABLE patients ADD COLUMN is_emergency INTEGER NOT NULL DEFAULT 0;"),
            ("review_required", "ALTER TABLE patients ADD COLUMN review_required INTEGER NOT NULL DEFAULT 0;"),
            ("missing_explanation", "ALTER TABLE patients ADD COLUMN missing_explanation TEXT;"),
            ("assigned_doctor_id", "ALTER TABLE patients ADD COLUMN assigned_doctor_id TEXT;"),
            ("workflow_status", "ALTER TABLE patients ADD COLUMN workflow_status TEXT NOT NULL DEFAULT 'WAITING';"),
            ("queue_position_reason", "ALTER TABLE patients ADD COLUMN queue_position_reason TEXT;"),
            ("queue_updated_at", "ALTER TABLE patients ADD COLUMN queue_updated_at TEXT;"),
            ("paused_from_doctor_id", "ALTER TABLE patients ADD COLUMN paused_from_doctor_id TEXT;"),
            ("pause_reason", "ALTER TABLE patients ADD COLUMN pause_reason TEXT;"),
            ("paused_at", "ALTER TABLE patients ADD COLUMN paused_at TEXT;"),
        ]
        for col_name, alter_sql in migrations:
            if col_name not in cols:
                conn.execute(alter_sql)

        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_patients_emergency ON patients (is_emergency DESC, priority_rank ASC, arrival_time ASC);"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_patients_workflow ON patients (workflow_status);"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_assignments_active ON doctor_assignments (status, doctor_id, patient_id);"
        )

        # Backfill workflow_status for legacy rows so every existing record displays cleanly
        conn.execute(
            """
            UPDATE patients
            SET workflow_status = CASE
                WHEN current_review_status = 'Reviewed' THEN 'REVIEW COMPLETED'
                WHEN assigned_doctor_id IS NOT NULL AND assigned_doctor_id != '' THEN 'UNDER REVIEW'
                WHEN is_emergency = 1 OR current_review_status = 'EMERGENCY' THEN 'EMERGENCY'
                WHEN review_required = 1 OR current_review_status = 'Awaiting Information' THEN 'REVIEW REQUIRED'
                ELSE 'WAITING'
            END
            WHERE workflow_status IS NULL OR workflow_status = ''
               OR (current_review_status = 'Reviewed' AND workflow_status != 'REVIEW COMPLETED')
               OR ((is_emergency = 1 OR current_review_status = 'EMERGENCY') AND workflow_status = 'WAITING')
            """
        )

        # Seed the 4 default doctors if not already present (never overwrites live state)
        from datetime import datetime, timezone
        seed_ts = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        for doc in DEFAULT_DOCTORS:
            conn.execute(
                """
                INSERT OR IGNORE INTO doctors (
                    doctor_id, name, specialty, availability_status,
                    current_patient_id, review_start_time, review_completion_status,
                    reviews_completed, updated_at
                )
                VALUES (?, ?, ?, ?, NULL, NULL, 'Idle', 0, ?)
                """,
                (doc["doctor_id"], doc["name"], doc["specialty"], doc["availability_status"], seed_ts),
            )

        # Seed default persistent app settings
        default_settings = {
            "surge_threshold_per_hour": str(SURGE_THRESHOLD_PER_HOUR),
            "auto_assign_doctors": "false",
            "realistic_queue_ordering": "true",
        }
        for key, val in default_settings.items():
            conn.execute(
                "INSERT OR IGNORE INTO app_settings (setting_key, setting_value, updated_at) VALUES (?, ?, ?)",
                (key, val, seed_ts),
            )


def get_setting(key: str, default: str = "", db_path: Path | str | None = None) -> str:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT setting_value FROM app_settings WHERE setting_key = ?", (key,)
        ).fetchone()
    return str(row["setting_value"]) if row else default


def set_setting(key: str, value: str, db_path: Path | str | None = None) -> None:
    from datetime import datetime, timezone
    ts = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO app_settings (setting_key, setting_value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(setting_key) DO UPDATE SET setting_value = excluded.setting_value, updated_at = excluded.updated_at
            """,
            (key, str(value), ts),
        )
