"""SQLite persistence layer for TriageFlow AI.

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

from config import DB_PATH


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
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                last_reassessment_at TEXT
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

        # Safe schema migration for existing SQLite databases created before is_emergency existed
        cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(patients)").fetchall()
        }
        if "is_emergency" not in cols:
            conn.execute(
                "ALTER TABLE patients ADD COLUMN is_emergency INTEGER NOT NULL DEFAULT 0;"
            )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_patients_emergency ON patients (is_emergency DESC, priority_rank ASC, arrival_time ASC);"
        )
