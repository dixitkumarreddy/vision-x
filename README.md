# CarePriority – Intelligent Emergency Patient Prioritization System

**AI-Assisted Emergency Triage Support Prototype**  
Built for the **EPOCH ZERO 8-Hour Hackathon** (MIC Club, SNIST) — **Healthcare 2.4: Forty Patients, One Hour**.

> **Safety Disclaimer:** CarePriority – Intelligent Emergency Patient Prioritization System is a **hackathon prototype** using simulated, configurable workflow rules and AI-assisted intake observations. It does **NOT** diagnose patients, prescribe medication, recommend treatment independently, or replace clinical judgment.

---

## Problem Overview

A casualty desk receives **40 patients in one hour**. Intake information is frequently incomplete, and serious cases risk waiting behind minor complaints. Hospital staff need a clear way to:

- View incoming patient information quickly.
- Identify cases with urgent warning flags and missing readings.
- Understand *why* a case was flagged (separating reported data, AI observations, and staff decisions).
- Reassess patients dynamically as vitals or symptoms change.
- Manually override priorities with a full audit trail.

## Key Features

1. **Overview Dashboard** — Live SQLite-backed KPIs, queue breakdown chart, top priority patients, recent activity, recent staff overrides, and an arrival **Surge Indicator**.
2. **Patient Registration** — Quick intake form allowing incomplete records (blank values remain `None` and are flagged as missing — never silently normalized).
3. **Structured Gemini AI Integration** — Uses the official `google-genai` SDK (`gemini-3.5-flash-lite`) with strict non-diagnostic system instructions and validated JSON output. Graceful fallback if the API fails, with a manual retry button.
4. **Deterministic Triage Rule Engine** — Completely separate from Gemini. Applies configurable, staff-approved simulated demo thresholds to assign review categories:
   - `Immediate Clinical Review`
   - `Urgent Clinical Review`
   - `Awaiting Information`
   - `Standard Clinical Review`
   - `Reviewed`
5. **Live Triage Queue** — Search by Patient ID or complaint, filter by priority/status/warning flags/missing info, sort by priority or arrival time, and mark patients reviewed directly.
6. **Patient Details** — Clearly separates (1) Patient-Reported Information, (2) AI-Generated Observations, and (3) Staff Decisions.
7. **Dynamic Reassessment** — Updates vitals/symptoms while preserving prior vital snapshots in SQLite, re-evaluates rules, alerts staff on escalations, and never silently downgrades staff overrides.
8. **Staff Override & Audit History** — Mandatory reason logging, immutable SQLite `audit_logs` table, filtering by patient ID / event type / date, and CSV export.
9. **40-Patient Synthetic Demo Scenario** — Load, clear, or reset 40 fictional patients arriving within one hour (`data/sample_patients.json`).

---

## Architecture

```mermaid
flowchart TD
    UI["Streamlit UI (app.py & components/)"] --> PS["patient_service.py"]
    PS --> VAL["utils/validators.py"]
    PS --> TE["triage_engine.py (Simulated Rules)"]
    PS --> GS["gemini_service.py (google-genai)"]
    PS --> AS["audit_service.py"]
    PS --> DB["database.py (SQLite)"]
    GS -. "Structured JSON (advisory only)" .-> DB
    AS --> DB
    DEMO["utils/sample_data.py (40 Synthetic Cases)"] --> PS
```

## Technology Stack

- **Python 3.11+** (verified on Python 3.14)
- **Streamlit** (frontend & interactive dashboard)
- **SQLite** (persistent records, vital history, assessments, and audit logs)
- **Google Gemini API** (`google-genai` SDK, `gemini-3.5-flash-lite`)
- **python-dotenv** (environment variable management)
- **Pandas** (tabular summaries and exports)

---

## Setup Instructions

1. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure environment variables**
   Copy `.env.example` to `.env` and add your Gemini API key:
   ```env
   GEMINI_API_KEY=your_api_key_here
   GEMINI_MODEL=gemini-3.5-flash-lite
   SURGE_THRESHOLD_PER_HOUR=20
   DB_PATH=data/triageflow.db
   ```
   > Never commit `.env` or API keys to GitHub. `.env` is excluded via `.gitignore`.

3. **Run the application**
   ```bash
   streamlit run app.py
   ```

---

## Demo Instructions ("Forty Patients, One Hour")

1. Open the app and click **Load 40 Demo** (or go to **Demo Data Management**).
2. Observe the **High Arrival Surge Indicator** on the Dashboard (40 arrivals in 60 minutes).
3. Go to **Live Triage Queue** to see `Immediate` and `Urgent` cases prioritized above minor complaints, plus `Awaiting Information` cases flagged for missing vitals.
4. Open a patient (e.g., `P-001` or `P-013`) in **Patient Details** and click **Retry Gemini Analysis** to generate structured AI observations live.
5. Go to **Patient Reassessment**, select a stable patient (e.g., `P-027`), enter worsening vitals (e.g., `SpO2 = 88`, `HR = 135`), and submit to see the **escalation alert** and queue jump.
6. Apply a **Staff Override** with a documented reason, then verify the immutable record in **Audit History** (and export CSV if desired).

---

## Database Schema (SQLite)

- `patients` — Patient intake fields, vitals, current review priority/status, override metadata, flags, timestamps.
- `patient_assessments` — Snapshots of rule explanations and validated Gemini JSON output.
- `vital_history` — Preserved previous and updated vitals recorded during reassessments.
- `audit_logs` — Event ID, patient ID, event type, previous/new value, reason, actor, and timestamp.

---

## Limitations

- Triage thresholds and keyword indicators are simulated prototype rules, **not** clinically validated protocols (e.g., ESI/NEWS2).
- Demo mode uses 100% synthetic data; do **not** enter real patient health information (PHI).
- Single-node SQLite storage is intended for local hackathon demonstration; production deployments require hardened auth, encryption, audit immutability, and regulatory review.
