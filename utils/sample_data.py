"""Synthetic demo dataset generator and loader for 'Forty Patients, One Hour'.

All records are strictly fictional synthetic demo data. No real patient data is used.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from audit_service import log_event
from config import EVENT_DEMO_LOADED, EVENT_DEMO_RESET, SAMPLE_PATIENTS_PATH
from patient_service import clear_all_data, get_patient, register_patient

# 40 fictional synthetic patient templates (varied ages, complaints, complete/incomplete vitals)
_TEMPLATES: list[dict[str, Any]] = [
    # Immediate / high-concern cases
    {"name_or_identifier": "Synthetic Case 01", "age": 64, "sex": "Male", "complaint": "Chest pain radiating to left arm", "symptoms": "Sweating, chest tightness, mild nausea", "symptom_onset": "20 minutes ago", "pain_severity": 9, "heart_rate": 118, "blood_pressure": "168/102", "spo2": 93, "respiratory_rate": 24, "temperature": 36.9, "medical_history": "Hypertension, prior smoker", "existing_conditions": "Hypertension", "allergies": "Penicillin", "medications": "Amlodipine", "additional_notes": "Demo case — urgent cardiac review scenario"},
    {"name_or_identifier": "Synthetic Case 02", "age": 72, "sex": "Female", "complaint": "Severe shortness of breath", "symptoms": "Unable to speak full sentences, wheezing", "symptom_onset": "45 minutes ago", "pain_severity": 4, "heart_rate": 134, "blood_pressure": "146/90", "spo2": 87, "respiratory_rate": 32, "temperature": 37.4, "medical_history": "COPD", "existing_conditions": "COPD, Type 2 diabetes", "allergies": "None reported", "medications": "Salbutamol inhaler", "additional_notes": "Demo case — low SpO2 escalation"},
    {"name_or_identifier": "Synthetic Case 03", "age": 58, "sex": "Male", "complaint": "Slurred speech and facial droop", "symptoms": "Right-sided weakness noticed by family", "symptom_onset": "15 minutes ago", "pain_severity": None, "heart_rate": 92, "blood_pressure": "204/112", "spo2": 96, "respiratory_rate": 19, "temperature": 36.8, "medical_history": "Atrial fibrillation", "existing_conditions": "AFib", "allergies": "Unknown", "medications": "Warfarin", "additional_notes": "Demo case — neurological warning flag"},
    {"name_or_identifier": "Synthetic Case 04", "age": 29, "sex": "Female", "complaint": "Swollen throat after peanut snack", "symptoms": "Hives, hoarse voice, difficulty breathing", "symptom_onset": "10 minutes ago", "pain_severity": 5, "heart_rate": 138, "blood_pressure": "86/54", "spo2": 89, "respiratory_rate": 29, "temperature": 37.0, "medical_history": "Food allergies", "existing_conditions": "Asthma", "allergies": "Peanuts", "medications": "Occasional inhaler", "additional_notes": "Demo case — airway/allergy warning"},
    {"name_or_identifier": "Synthetic Case 05", "age": 41, "sex": "Male", "complaint": "Uncontrolled bleeding from forearm laceration", "symptoms": "Dizziness, pale skin, active bleeding", "symptom_onset": "25 minutes ago", "pain_severity": 8, "heart_rate": 128, "blood_pressure": "88/58", "spo2": 95, "respiratory_rate": 24, "temperature": 36.4, "medical_history": "None reported", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Demo case — workshop injury"},
    # Urgent cases
    {"name_or_identifier": "Synthetic Case 06", "age": 52, "sex": "Female", "complaint": "High fever and shaking chills", "symptoms": "Fatigue, cough, body aches", "symptom_onset": "2 days ago", "pain_severity": 6, "heart_rate": 116, "blood_pressure": "102/68", "spo2": 93, "respiratory_rate": 24, "temperature": 39.2, "medical_history": "Diabetes", "existing_conditions": "Type 2 diabetes", "allergies": "Sulfa drugs", "medications": "Metformin", "additional_notes": "Demo case — infectious symptoms"},
    {"name_or_identifier": "Synthetic Case 07", "age": 34, "sex": "Male", "complaint": "Moderate abdominal pain and vomiting", "symptoms": "Persistent vomiting, dehydration signs", "symptom_onset": "6 hours ago", "pain_severity": 8, "heart_rate": 112, "blood_pressure": "108/70", "spo2": 97, "respiratory_rate": 20, "temperature": 38.4, "medical_history": "None", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Demo case — reassessment candidate"},
    {"name_or_identifier": "Synthetic Case 08", "age": 79, "sex": "Male", "complaint": "New confusion and dizziness", "symptoms": "Disoriented to time, unsteady gait", "symptom_onset": "3 hours ago", "pain_severity": None, "heart_rate": 52, "blood_pressure": "98/60", "spo2": 94, "respiratory_rate": 18, "temperature": 36.2, "medical_history": "Hypertension", "existing_conditions": "CKD stage 2", "allergies": "Unknown", "medications": "Metoprolol", "additional_notes": "Demo case — elderly altered mentation"},
    {"name_or_identifier": "Synthetic Case 09", "age": 19, "sex": "Female", "complaint": "Asthma flare with wheezing", "symptoms": "Shortness of breath after exercise", "symptom_onset": "1 hour ago", "pain_severity": 3, "heart_rate": 114, "blood_pressure": "116/74", "spo2": 92, "respiratory_rate": 25, "temperature": 36.9, "medical_history": "Childhood asthma", "existing_conditions": "Asthma", "allergies": "Dust mites", "medications": "Inhaler", "additional_notes": "Demo case — respiratory reassessment"},
    {"name_or_identifier": "Synthetic Case 10", "age": 66, "sex": "Female", "complaint": "Head injury after ground-level fall", "symptoms": "Mild headache, scalp bump", "symptom_onset": "40 minutes ago", "pain_severity": 5, "heart_rate": 84, "blood_pressure": "152/88", "spo2": 98, "respiratory_rate": 16, "temperature": 36.7, "medical_history": "Blood thinners", "existing_conditions": "Hypertension", "allergies": "NKDA", "medications": "Apixaban", "additional_notes": "Demo case — anticoagulant fall risk"},
    {"name_or_identifier": "Synthetic Case 11", "age": 45, "sex": "Male", "complaint": "Sudden severe headache", "symptoms": "Photophobia, nausea", "symptom_onset": "1 hour ago", "pain_severity": 9, "heart_rate": 98, "blood_pressure": "164/98", "spo2": 98, "respiratory_rate": 18, "temperature": 37.0, "medical_history": "Migraines", "existing_conditions": "None", "allergies": "NKDA", "medications": "Ibuprofen", "additional_notes": "Demo case — worse than usual headache"},
    {"name_or_identifier": "Synthetic Case 12", "age": 24, "sex": "Male", "complaint": "Suspected ankle fracture after sports", "symptoms": "Swelling, inability to bear weight", "symptom_onset": "50 minutes ago", "pain_severity": 8, "heart_rate": 102, "blood_pressure": "126/80", "spo2": 99, "respiratory_rate": 18, "temperature": 36.8, "medical_history": "None", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Demo case — orthopedic trauma"},
    # Incomplete information cases (Awaiting Information)
    {"name_or_identifier": "Synthetic Case 13", "age": None, "sex": "Unknown", "complaint": "Found dizzy outside entrance", "symptoms": "Unsteady, reluctant to answer", "symptom_onset": None, "pain_severity": None, "heart_rate": None, "blood_pressure": None, "spo2": None, "respiratory_rate": None, "temperature": None, "medical_history": None, "existing_conditions": None, "allergies": "Unknown", "medications": None, "additional_notes": "Demo case — completely missing vitals (do NOT treat as normal)"},
    {"name_or_identifier": "Synthetic Case 14", "age": 37, "sex": "Female", "complaint": "General weakness and fatigue", "symptoms": "Tired since morning", "symptom_onset": "4 hours ago", "pain_severity": None, "heart_rate": 88, "blood_pressure": None, "spo2": None, "respiratory_rate": None, "temperature": 37.1, "medical_history": "Anemia", "existing_conditions": None, "allergies": None, "medications": None, "additional_notes": "Demo case — missing BP, SpO2, RR"},
    {"name_or_identifier": "Synthetic Case 15", "age": 61, "sex": "Male", "complaint": "Intermittent chest discomfort", "symptoms": "Mild pressure earlier today", "symptom_onset": "2 hours ago", "pain_severity": None, "heart_rate": None, "blood_pressure": None, "spo2": None, "respiratory_rate": None, "temperature": None, "medical_history": None, "existing_conditions": None, "allergies": None, "medications": None, "additional_notes": "Demo case — incomplete vitals, needs prompt triage"},
    {"name_or_identifier": "Synthetic Case 16", "age": 48, "sex": "Female", "complaint": "Back pain after lifting", "symptoms": "Stiffness in lower back", "symptom_onset": "Today", "pain_severity": 6, "heart_rate": None, "blood_pressure": None, "spo2": None, "respiratory_rate": None, "temperature": None, "medical_history": "Back strain", "existing_conditions": None, "allergies": "NKDA", "medications": None, "additional_notes": "Demo case — vitals pending at desk"},
    {"name_or_identifier": "Synthetic Case 17", "age": 22, "sex": "Male", "complaint": "Rash on forearms", "symptoms": "Mild itching, no swelling", "symptom_onset": "Yesterday", "pain_severity": 2, "heart_rate": 78, "blood_pressure": None, "spo2": None, "respiratory_rate": None, "temperature": None, "medical_history": None, "existing_conditions": None, "allergies": "Unknown", "medications": None, "additional_notes": "Demo case — missing vitals"},
    {"name_or_identifier": "Synthetic Case 18", "age": 55, "sex": "Male", "complaint": None, "symptoms": "Family says not feeling right", "symptom_onset": None, "pain_severity": None, "heart_rate": None, "blood_pressure": "142/88", "spo2": None, "respiratory_rate": None, "temperature": None, "medical_history": "Hypertension", "existing_conditions": None, "allergies": None, "medications": None, "additional_notes": "Demo case — missing primary complaint and core vitals"},
    {"name_or_identifier": "Synthetic Case 19", "age": 31, "sex": "Female", "complaint": "Palpitations after coffee", "symptoms": "Brief racing heart sensation", "symptom_onset": "30 minutes ago", "pain_severity": 2, "heart_rate": 112, "blood_pressure": None, "spo2": None, "respiratory_rate": None, "temperature": None, "medical_history": "Anxiety", "existing_conditions": None, "allergies": "NKDA", "medications": None, "additional_notes": "Demo case — reassessment candidate"},
    {"name_or_identifier": "Synthetic Case 20", "age": 69, "sex": "Female", "complaint": "Mild cough and low appetite", "symptoms": "Dry cough for 3 days", "symptom_onset": "3 days ago", "pain_severity": 1, "heart_rate": 86, "blood_pressure": None, "spo2": None, "respiratory_rate": None, "temperature": 37.6, "medical_history": "Hypertension", "existing_conditions": None, "allergies": "Unknown", "medications": "Lisinopril", "additional_notes": "Demo case — awaiting SpO2 check"},
    # Standard cases (21–40)
    {"name_or_identifier": "Synthetic Case 21", "age": 27, "sex": "Male", "complaint": "Minor wrist sprain", "symptoms": "Mild soreness, full finger movement", "symptom_onset": "2 hours ago", "pain_severity": 4, "heart_rate": 76, "blood_pressure": "118/76", "spo2": 99, "respiratory_rate": 15, "temperature": 36.7, "medical_history": "None", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 22", "age": 33, "sex": "Female", "complaint": "Sore throat and runny nose", "symptoms": "Mild throat discomfort", "symptom_onset": "2 days ago", "pain_severity": 3, "heart_rate": 80, "blood_pressure": "114/72", "spo2": 99, "respiratory_rate": 16, "temperature": 37.3, "medical_history": "None", "existing_conditions": "None", "allergies": "NKDA", "medications": "Paracetamol", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 23", "age": 46, "sex": "Male", "complaint": "Superficial finger cut", "symptoms": "Bleeding controlled with bandage", "symptom_onset": "1 hour ago", "pain_severity": 3, "heart_rate": 74, "blood_pressure": "126/80", "spo2": 98, "respiratory_rate": 16, "temperature": 36.6, "medical_history": "None", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 24", "age": 38, "sex": "Female", "complaint": "Mild tension headache", "symptoms": "Dull pressure around forehead", "symptom_onset": "5 hours ago", "pain_severity": 4, "heart_rate": 72, "blood_pressure": "120/78", "spo2": 99, "respiratory_rate": 14, "temperature": 36.8, "medical_history": "None", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 25", "age": 21, "sex": "Male", "complaint": "Earache (right ear)", "symptoms": "Mild throbbing, no fever", "symptom_onset": "1 day ago", "pain_severity": 4, "heart_rate": 78, "blood_pressure": "116/74", "spo2": 99, "respiratory_rate": 15, "temperature": 36.9, "medical_history": "None", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 26", "age": 54, "sex": "Female", "complaint": "Medication refill inquiry", "symptoms": "Feels well, ran out of tablets", "symptom_onset": "N/A", "pain_severity": 0, "heart_rate": 70, "blood_pressure": "132/82", "spo2": 98, "respiratory_rate": 15, "temperature": 36.6, "medical_history": "Hypertension", "existing_conditions": "Hypertension", "allergies": "NKDA", "medications": "Losartan", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 27", "age": 42, "sex": "Male", "complaint": "Mild indigestion after meal", "symptoms": "Bloating, mild heartburn", "symptom_onset": "3 hours ago", "pain_severity": 3, "heart_rate": 75, "blood_pressure": "124/79", "spo2": 99, "respiratory_rate": 16, "temperature": 36.7, "medical_history": "Acid reflux", "existing_conditions": "GERD", "allergies": "NKDA", "medications": "Omeprazole", "additional_notes": "Synthetic demo case — monitor for change"},
    {"name_or_identifier": "Synthetic Case 28", "age": 29, "sex": "Female", "complaint": "Twisted knee walking downstairs", "symptoms": "Mild tenderness, able to walk", "symptom_onset": "3 hours ago", "pain_severity": 4, "heart_rate": 82, "blood_pressure": "112/70", "spo2": 99, "respiratory_rate": 16, "temperature": 36.8, "medical_history": "None", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 29", "age": 63, "sex": "Male", "complaint": "Eye irritation from dust", "symptoms": "Watering, redness", "symptom_onset": "2 hours ago", "pain_severity": 3, "heart_rate": 74, "blood_pressure": "130/80", "spo2": 98, "respiratory_rate": 15, "temperature": 36.7, "medical_history": "None", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 30", "age": 35, "sex": "Female", "complaint": "Mild cough without fever", "symptoms": "Occasional dry cough", "symptom_onset": "4 days ago", "pain_severity": 1, "heart_rate": 76, "blood_pressure": "118/76", "spo2": 98, "respiratory_rate": 16, "temperature": 37.0, "medical_history": "None", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 31", "age": 49, "sex": "Male", "complaint": "Minor kitchen burn on thumb", "symptoms": "Small red patch, no blisters", "symptom_onset": "30 minutes ago", "pain_severity": 4, "heart_rate": 80, "blood_pressure": "128/82", "spo2": 99, "respiratory_rate": 16, "temperature": 36.8, "medical_history": "None", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 32", "age": 26, "sex": "Female", "complaint": "Mild seasonal allergy symptoms", "symptoms": "Sneezing, itchy eyes", "symptom_onset": "2 days ago", "pain_severity": 1, "heart_rate": 74, "blood_pressure": "110/70", "spo2": 99, "respiratory_rate": 14, "temperature": 36.6, "medical_history": "Allergic rhinitis", "existing_conditions": "None", "allergies": "Pollen", "medications": "Cetirizine", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 33", "age": 57, "sex": "Male", "complaint": "Routine wound dressing check", "symptoms": "Healing well, no redness", "symptom_onset": "N/A", "pain_severity": 1, "heart_rate": 68, "blood_pressure": "126/78", "spo2": 98, "respiratory_rate": 15, "temperature": 36.7, "medical_history": "Prior minor laceration", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 34", "age": 40, "sex": "Female", "complaint": "Mild lower back ache", "symptoms": "Muscle stiffness after sitting", "symptom_onset": "2 days ago", "pain_severity": 4, "heart_rate": 72, "blood_pressure": "120/76", "spo2": 99, "respiratory_rate": 15, "temperature": 36.8, "medical_history": "None", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 35", "age": 30, "sex": "Male", "complaint": "Toothache", "symptoms": "Localized jaw soreness", "symptom_onset": "1 day ago", "pain_severity": 5, "heart_rate": 78, "blood_pressure": "122/78", "spo2": 99, "respiratory_rate": 16, "temperature": 37.1, "medical_history": "Dental cavity", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 36", "age": 68, "sex": "Female", "complaint": "Follow-up blood pressure check", "symptoms": "Asymptomatic, felt anxious earlier", "symptom_onset": "N/A", "pain_severity": 0, "heart_rate": 78, "blood_pressure": "138/84", "spo2": 97, "respiratory_rate": 16, "temperature": 36.7, "medical_history": "Hypertension", "existing_conditions": "Hypertension", "allergies": "NKDA", "medications": "Amlodipine", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 37", "age": 23, "sex": "Male", "complaint": "Mild insect bite on calf", "symptoms": "Small itchy bump", "symptom_onset": "6 hours ago", "pain_severity": 2, "heart_rate": 72, "blood_pressure": "118/74", "spo2": 99, "respiratory_rate": 14, "temperature": 36.8, "medical_history": "None", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 38", "age": 50, "sex": "Female", "complaint": "Neck stiffness after sleeping", "symptoms": "Mild soreness turning head", "symptom_onset": "Morning", "pain_severity": 3, "heart_rate": 70, "blood_pressure": "122/78", "spo2": 99, "respiratory_rate": 15, "temperature": 36.7, "medical_history": "None", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 39", "age": 44, "sex": "Male", "complaint": "Minor knee scrape", "symptoms": "Cleaned at home", "symptom_onset": "1 hour ago", "pain_severity": 2, "heart_rate": 74, "blood_pressure": "124/80", "spo2": 99, "respiratory_rate": 15, "temperature": 36.6, "medical_history": "None", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Synthetic demo case"},
    {"name_or_identifier": "Synthetic Case 40", "age": 36, "sex": "Female", "complaint": "Mild nausea after travel", "symptoms": "Motion sickness, settled now", "symptom_onset": "2 hours ago", "pain_severity": 1, "heart_rate": 76, "blood_pressure": "114/74", "spo2": 99, "respiratory_rate": 15, "temperature": 36.7, "medical_history": "None", "existing_conditions": "None", "allergies": "NKDA", "medications": "None", "additional_notes": "Synthetic demo case — stable arrival"},
]


def generate_sample_patients_json(output_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Build 40 fictional synthetic patient records spread across 1 hour and save to JSON."""
    target = Path(output_path) if output_path is not None else Path(SAMPLE_PATIENTS_PATH)
    target.parent.mkdir(parents=True, exist_ok=True)

    now = datetime.now(timezone.utc).astimezone().replace(second=0, microsecond=0)
    start_time = now - timedelta(minutes=59)

    records: list[dict[str, Any]] = []
    for idx, tpl in enumerate(_TEMPLATES, start=1):
        arrival_dt = start_time + timedelta(minutes=int((idx - 1) * (58 / 39)))
        rec = {
            "patient_id": f"P-{idx:03d}",
            **tpl,
            "arrival_time": arrival_dt.isoformat(timespec="seconds"),
            "is_demo": True,
        }
        records.append(rec)

    target.write_text(json.dumps(records, indent=2), encoding="utf-8")
    return records


def get_sample_patients(path: Path | str | None = None) -> list[dict[str, Any]]:
    target = Path(path) if path is not None else Path(SAMPLE_PATIENTS_PATH)
    if not target.exists():
        return generate_sample_patients_json(target)
    return json.loads(target.read_text(encoding="utf-8"))


def load_demo_patients(actor: str = "Demo Staff", db_path: Path | str | None = None) -> dict[str, int]:
    """Load the 40 synthetic demo patients into SQLite without overwriting existing IDs."""
    records = get_sample_patients()
    loaded = 0
    skipped = 0
    for rec in records:
        pid = rec["patient_id"]
        if get_patient(pid, db_path=db_path) is not None:
            skipped += 1
            continue
        res = register_patient(
            raw_data=rec,
            actor=actor,
            run_ai=False,  # fast deterministic load; staff can trigger Gemini on any patient
            is_demo=True,
            patient_id=pid,
            db_path=db_path,
        )
        if res["ok"]:
            loaded += 1
    if loaded > 0:
        log_event(
            event_type=EVENT_DEMO_LOADED,
            actor=actor,
            patient_id=None,
            previous_value=None,
            new_value=f"{loaded} synthetic demo patients",
            reason="Loaded 'Forty Patients, One Hour' demo dataset (rules-only initial evaluation).",
            db_path=db_path,
        )
    return {"loaded": loaded, "skipped": skipped}


def reset_demo_scenario(actor: str = "Demo Staff", db_path: Path | str | None = None) -> dict[str, int]:
    """Clear current patient records and reload a fresh 40-patient scenario."""
    cleared = clear_all_data(actor=actor, event_type=EVENT_DEMO_RESET, db_path=db_path)
    # Regenerate fresh timestamps for the current hour
    generate_sample_patients_json()
    res = load_demo_patients(actor=actor, db_path=db_path)
    return {"cleared": cleared, **res}


# Additional synthetic demo datasets for hackathon testing & variety
_MASS_CASUALTY_TEMPLATES: list[dict[str, Any]] = [
    {"name_or_identifier": "Trauma Case 01", "age": 32, "sex": "Male", "complaint": "Uncontrolled bleeding after collision", "symptoms": "Pale, cold extremities, severe bleeding", "symptom_onset": "12 minutes ago", "pain_severity": 9, "heart_rate": 138, "blood_pressure": "82/50", "spo2": 88, "respiratory_rate": 32, "temperature": 35.9, "allergies": "Unknown"},
    {"name_or_identifier": "Trauma Case 02", "age": 45, "sex": "Female", "complaint": "Chest pain and severe shortness of breath", "symptoms": "Crush injury chest, cyanosis", "symptom_onset": "18 minutes ago", "pain_severity": 10, "heart_rate": 132, "blood_pressure": "90/58", "spo2": 86, "respiratory_rate": 34, "temperature": 36.2, "allergies": "Unknown"},
    {"name_or_identifier": "Trauma Case 03", "age": 27, "sex": "Male", "complaint": "Unresponsive bystander found at scene", "symptoms": "Minimal response to voice", "symptom_onset": "10 minutes ago", "pain_severity": None, "heart_rate": 42, "blood_pressure": "84/52", "spo2": 85, "respiratory_rate": 9, "temperature": 35.4, "allergies": "Unknown"},
    {"name_or_identifier": "Trauma Case 04", "age": 51, "sex": "Female", "complaint": "Head injury with new confusion", "symptoms": "Disoriented, scalp laceration", "symptom_onset": "20 minutes ago", "pain_severity": 7, "heart_rate": 112, "blood_pressure": "166/98", "spo2": 94, "respiratory_rate": 22, "temperature": 36.7, "allergies": "NKDA"},
    {"name_or_identifier": "Trauma Case 05", "age": 39, "sex": "Male", "complaint": "Open lower leg fracture", "symptoms": "Severe swelling, heavy pain", "symptom_onset": "25 minutes ago", "pain_severity": 9, "heart_rate": 118, "blood_pressure": "106/68", "spo2": 96, "respiratory_rate": 22, "temperature": 36.5, "allergies": "Penicillin"},
    {"name_or_identifier": "Trauma Case 06", "age": 60, "sex": "Male", "complaint": "Difficulty breathing after smoke exposure", "symptoms": "Wheezing, hoarse voice, cough", "symptom_onset": "15 minutes ago", "pain_severity": 5, "heart_rate": 124, "blood_pressure": "148/92", "spo2": 89, "respiratory_rate": 28, "temperature": 37.0, "allergies": "NKDA"},
    {"name_or_identifier": "Trauma Case 07", "age": 24, "sex": "Female", "complaint": "Burn injuries on both forearms", "symptoms": "Painful blistering skin", "symptom_onset": "22 minutes ago", "pain_severity": 8, "heart_rate": 116, "blood_pressure": "114/72", "spo2": 97, "respiratory_rate": 22, "temperature": 37.3, "allergies": "NKDA"},
    {"name_or_identifier": "Trauma Case 08", "age": 35, "sex": "Male", "complaint": "Abdominal pain after seat-belt impact", "symptoms": "Bruising, nausea, dizziness", "symptom_onset": "30 minutes ago", "pain_severity": 8, "heart_rate": 122, "blood_pressure": "94/60", "spo2": 95, "respiratory_rate": 24, "temperature": 36.3, "allergies": "Unknown"},
    {"name_or_identifier": "Trauma Case 09", "age": 48, "sex": "Female", "complaint": "Suspected shoulder dislocation", "symptoms": "Visible deformity, unable to lift arm", "symptom_onset": "35 minutes ago", "pain_severity": 8, "heart_rate": 106, "blood_pressure": "134/84", "spo2": 98, "respiratory_rate": 19, "temperature": 36.7, "allergies": "NKDA"},
    {"name_or_identifier": "Trauma Case 10", "age": 29, "sex": "Male", "complaint": "Deep hand cut from glass", "symptoms": "Bleeding slowed with wrap", "symptom_onset": "40 minutes ago", "pain_severity": 6, "heart_rate": 96, "blood_pressure": "124/80", "spo2": 99, "respiratory_rate": 17, "temperature": 36.8, "allergies": "NKDA"},
    {"name_or_identifier": "Trauma Case 11", "age": 66, "sex": "Female", "complaint": "Back pain and dizziness after fall", "symptoms": "Limited mobility, mild shock", "symptom_onset": "28 minutes ago", "pain_severity": 7, "heart_rate": 110, "blood_pressure": None, "spo2": None, "respiratory_rate": None, "temperature": None, "allergies": "Unknown"},
    {"name_or_identifier": "Trauma Case 12", "age": 41, "sex": "Male", "complaint": "Minor facial abrasions", "symptoms": "Superficial scrapes, alert", "symptom_onset": "45 minutes ago", "pain_severity": 3, "heart_rate": 84, "blood_pressure": "128/82", "spo2": 98, "respiratory_rate": 16, "temperature": 36.8, "allergies": "NKDA"},
    {"name_or_identifier": "Trauma Case 13", "age": 22, "sex": "Female", "complaint": "Sprained neck from rear impact", "symptoms": "Stiffness, mild headache", "symptom_onset": "50 minutes ago", "pain_severity": 5, "heart_rate": 88, "blood_pressure": "116/74", "spo2": 99, "respiratory_rate": 16, "temperature": 36.7, "allergies": "NKDA"},
    {"name_or_identifier": "Trauma Case 14", "age": 54, "sex": "Male", "complaint": "Rib tenderness after impact", "symptoms": "Pain with deep breath", "symptom_onset": "38 minutes ago", "pain_severity": 6, "heart_rate": 100, "blood_pressure": "136/86", "spo2": 95, "respiratory_rate": 21, "temperature": 36.9, "allergies": "NKDA"},
    {"name_or_identifier": "Trauma Case 15", "age": 19, "sex": "Female", "complaint": "Bruised knee and wrist", "symptoms": "Able to walk slowly", "symptom_onset": "55 minutes ago", "pain_severity": 4, "heart_rate": 82, "blood_pressure": "114/72", "spo2": 99, "respiratory_rate": 16, "temperature": 36.8, "allergies": "NKDA"},
]

_RESPIRATORY_TEMPLATES: list[dict[str, Any]] = [
    {"name_or_identifier": "Resp Case 01", "age": 6, "sex": "Female", "complaint": "Severe shortness of breath and wheezing", "symptoms": "Struggling to breathe, retractions", "symptom_onset": "30 minutes ago", "pain_severity": 3, "heart_rate": 144, "blood_pressure": "96/60", "spo2": 88, "respiratory_rate": 36, "temperature": 37.9, "existing_conditions": "Asthma"},
    {"name_or_identifier": "Resp Case 02", "age": 9, "sex": "Male", "complaint": "High fever and cough", "symptoms": "Chills, lethargy, poor intake", "symptom_onset": "1 day ago", "pain_severity": 4, "heart_rate": 126, "blood_pressure": "102/66", "spo2": 93, "respiratory_rate": 28, "temperature": 39.6, "existing_conditions": "None"},
    {"name_or_identifier": "Resp Case 03", "age": 14, "sex": "Female", "complaint": "Asthma flare after gym class", "symptoms": "Tight chest, audible wheezing", "symptom_onset": "1 hour ago", "pain_severity": 3, "heart_rate": 116, "blood_pressure": "112/70", "spo2": 92, "respiratory_rate": 24, "temperature": 36.8, "existing_conditions": "Asthma"},
    {"name_or_identifier": "Resp Case 04", "age": 4, "sex": "Male", "complaint": "Barking cough at night", "symptoms": "Hoarse voice, mild stridor", "symptom_onset": "4 hours ago", "pain_severity": 2, "heart_rate": 120, "blood_pressure": None, "spo2": 95, "respiratory_rate": 26, "temperature": 38.2, "existing_conditions": "None"},
    {"name_or_identifier": "Resp Case 05", "age": 12, "sex": "Female", "complaint": "Persistent vomiting with fever", "symptoms": "Weakness, dry mouth", "symptom_onset": "12 hours ago", "pain_severity": 5, "heart_rate": 114, "blood_pressure": "104/66", "spo2": 97, "respiratory_rate": 20, "temperature": 38.7, "existing_conditions": "None"},
    {"name_or_identifier": "Resp Case 06", "age": 68, "sex": "Male", "complaint": "Worsening COPD shortness of breath", "symptoms": "Productive cough, fatigue", "symptom_onset": "2 days ago", "pain_severity": 2, "heart_rate": 112, "blood_pressure": "148/88", "spo2": 90, "respiratory_rate": 25, "temperature": 37.8, "existing_conditions": "COPD"},
    {"name_or_identifier": "Resp Case 07", "age": 31, "sex": "Female", "complaint": "Allergic reaction with hives", "symptoms": "Itching, mild throat tightness", "symptom_onset": "40 minutes ago", "pain_severity": 3, "heart_rate": 108, "blood_pressure": "116/76", "spo2": 96, "respiratory_rate": 20, "temperature": 36.9, "allergies": "Shellfish"},
    {"name_or_identifier": "Resp Case 08", "age": 8, "sex": "Male", "complaint": "Earache and mild fever", "symptoms": "Pulling at right ear", "symptom_onset": "1 day ago", "pain_severity": 5, "heart_rate": 98, "blood_pressure": "100/64", "spo2": 99, "respiratory_rate": 18, "temperature": 38.0, "existing_conditions": "None"},
    {"name_or_identifier": "Resp Case 09", "age": 16, "sex": "Female", "complaint": "Mild sore throat and congestion", "symptoms": "Sneezing, runny nose", "symptom_onset": "2 days ago", "pain_severity": 2, "heart_rate": 78, "blood_pressure": "112/72", "spo2": 99, "respiratory_rate": 16, "temperature": 37.2, "existing_conditions": "None"},
    {"name_or_identifier": "Resp Case 10", "age": 42, "sex": "Male", "complaint": "Dry cough for 5 days", "symptoms": "No fever, mild fatigue", "symptom_onset": "5 days ago", "pain_severity": 1, "heart_rate": 76, "blood_pressure": "124/78", "spo2": 98, "respiratory_rate": 16, "temperature": 36.8, "existing_conditions": "None"},
]

_INCOMPLETE_TEMPLATES: list[dict[str, Any]] = [
    {"name_or_identifier": "Incomplete 01", "age": None, "sex": "Unknown", "complaint": "Brought in drowsy, no history", "symptoms": None, "symptom_onset": None, "pain_severity": None, "heart_rate": None, "blood_pressure": None, "spo2": None, "respiratory_rate": None, "temperature": None},
    {"name_or_identifier": "Incomplete 02", "age": 54, "sex": "Male", "complaint": None, "symptoms": "Pointing to chest area", "symptom_onset": None, "pain_severity": None, "heart_rate": None, "blood_pressure": None, "spo2": None, "respiratory_rate": None, "temperature": None},
    {"name_or_identifier": "Incomplete 03", "age": 28, "sex": "Female", "complaint": "Weakness since afternoon", "symptoms": "Lightheaded", "symptom_onset": "Today", "pain_severity": None, "heart_rate": 94, "blood_pressure": None, "spo2": None, "respiratory_rate": None, "temperature": None},
    {"name_or_identifier": "Incomplete 04", "age": None, "sex": "Unknown", "complaint": "Found resting outside ER door", "symptoms": "Unable to give history", "symptom_onset": None, "pain_severity": None, "heart_rate": None, "blood_pressure": "150/95", "spo2": None, "respiratory_rate": None, "temperature": None},
    {"name_or_identifier": "Incomplete 05", "age": 71, "sex": "Male", "complaint": "Mild abdominal discomfort", "symptoms": "Nausea earlier", "symptom_onset": None, "pain_severity": None, "heart_rate": None, "blood_pressure": None, "spo2": 96, "respiratory_rate": None, "temperature": None},
    {"name_or_identifier": "Incomplete 06", "age": 39, "sex": "Female", "complaint": "Headache and blurred vision", "symptoms": "Incomplete triage interview", "symptom_onset": "2 hours ago", "pain_severity": None, "heart_rate": None, "blood_pressure": None, "spo2": None, "respiratory_rate": None, "temperature": None},
    {"name_or_identifier": "Incomplete 07", "age": 47, "sex": "Male", "complaint": "Skin rash spreading", "symptoms": "No vitals recorded yet", "symptom_onset": "Yesterday", "pain_severity": 2, "heart_rate": None, "blood_pressure": None, "spo2": None, "respiratory_rate": None, "temperature": None},
    {"name_or_identifier": "Incomplete 08", "age": 62, "sex": "Female", "complaint": "Shortness of breath earlier", "symptoms": "Resting now", "symptom_onset": None, "pain_severity": None, "heart_rate": None, "blood_pressure": None, "spo2": None, "respiratory_rate": None, "temperature": None},
    {"name_or_identifier": "Incomplete 09", "age": None, "sex": "Unknown", "complaint": "Fall at bus stop", "symptoms": "Scraped elbow, slow answers", "symptom_onset": "30 minutes ago", "pain_severity": None, "heart_rate": None, "blood_pressure": None, "spo2": None, "respiratory_rate": None, "temperature": None},
    {"name_or_identifier": "Incomplete 10", "age": 25, "sex": "Male", "complaint": None, "symptoms": None, "symptom_onset": None, "pain_severity": None, "heart_rate": 86, "blood_pressure": None, "spo2": None, "respiratory_rate": None, "temperature": None},
]

DEMO_DATASETS: dict[str, dict[str, Any]] = {
    "forty_one_hour": {
        "name": "Forty Patients, One Hour",
        "description": "Default hackathon scenario: 40 mixed cases (critical, urgent, incomplete, and standard) arriving across 60 minutes.",
        "prefix": "P",
        "count": 40,
    },
    "mass_casualty": {
        "name": "Mass Casualty Trauma Surge",
        "description": "15 high-acuity synthetic trauma, bleeding, burn, and head-injury arrivals for surge stress testing.",
        "prefix": "MC",
        "count": len(_MASS_CASUALTY_TEMPLATES),
    },
    "respiratory_rush": {
        "name": "Pediatric & Respiratory Rush",
        "description": "10 synthetic pediatric, asthma, fever, and respiratory distress arrivals.",
        "prefix": "PR",
        "count": len(_RESPIRATORY_TEMPLATES),
    },
    "incomplete_stress": {
        "name": "Incomplete Intake Stress Test",
        "description": "10 synthetic records with missing vitals, age, or complaints to verify missing != normal flagging.",
        "prefix": "IN",
        "count": len(_INCOMPLETE_TEMPLATES),
    },
}


def load_named_dataset(
    dataset_key: str,
    replace_existing: bool = False,
    actor: str = "Demo Staff",
    db_path: Path | str | None = None,
) -> dict[str, int]:
    """Load one of the built-in synthetic demo datasets into SQLite."""
    if dataset_key not in DEMO_DATASETS:
        raise ValueError(f"Unknown dataset key: {dataset_key}")

    cleared = 0
    if replace_existing:
        cleared = clear_all_data(actor=actor, event_type=EVENT_DEMO_RESET, db_path=db_path)

    if dataset_key == "forty_one_hour":
        if replace_existing:
            generate_sample_patients_json()
        res = load_demo_patients(actor=actor, db_path=db_path)
        return {"cleared": cleared, **res}

    template_map = {
        "mass_casualty": _MASS_CASUALTY_TEMPLATES,
        "respiratory_rush": _RESPIRATORY_TEMPLATES,
        "incomplete_stress": _INCOMPLETE_TEMPLATES,
    }
    meta = DEMO_DATASETS[dataset_key]
    templates = template_map[dataset_key]
    prefix = meta["prefix"]

    now = datetime.now(timezone.utc).astimezone().replace(second=0, microsecond=0)
    start_time = now - timedelta(minutes=max(10, len(templates) * 2))

    loaded = 0
    skipped = 0
    for idx, tpl in enumerate(templates, start=1):
        pid = f"{prefix}-{idx:03d}"
        if get_patient(pid, db_path=db_path) is not None:
            skipped += 1
            continue
        arrival_dt = start_time + timedelta(minutes=idx * 2)
        rec = {
            "patient_id": pid,
            "additional_notes": f"Synthetic dataset: {meta['name']}",
            **tpl,
            "arrival_time": arrival_dt.isoformat(timespec="seconds"),
            "is_demo": True,
        }
        res = register_patient(
            raw_data=rec,
            actor=actor,
            run_ai=False,
            is_demo=True,
            patient_id=pid,
            db_path=db_path,
        )
        if res["ok"]:
            loaded += 1

    if loaded > 0:
        log_event(
            event_type=EVENT_DEMO_LOADED,
            actor=actor,
            patient_id=None,
            previous_value=None,
            new_value=f"{loaded} patients ({meta['name']})",
            reason=f"Loaded synthetic dataset '{meta['name']}' (rules-only initial evaluation).",
            db_path=db_path,
        )
    return {"cleared": cleared, "loaded": loaded, "skipped": skipped}
