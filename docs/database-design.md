# Database Design

CAREEROS uses **PostgreSQL 16** managed with **SQLAlchemy 2.0** and **Alembic** migrations.

## Migrations
1. `9fbada55e761_initial_schema.py` — 15 core relational tables (Milestone 1).
2. `5417014abb06_milestone_2a_ingestion_engine.py` — Adds `monitor_runs` table and extends `sources`, `source_checks`, and `raw_documents` (Milestone 2A).

## Tables (16 Domain Tables + `alembic_version`)

| Table | Purpose | Key Constraints / Milestone 2A Additions |
| --- | --- | --- |
| `sources` | Registry of private job boards and official govt portals | `UNIQUE(connector_key, name)`. Added `organization`, `connector_type`, `review_status`, `request_timeout_seconds`, `request_delay_seconds`, `last_successful_check_at`, `last_content_hash`. |
| `source_checks` | Per-source poll history | FK `source_id`. Added `duration_ms`, `items_modified`. |
| `raw_documents` | Content-addressed immutable raw artifact archive | `UNIQUE(source_id, content_hash)`. Added `parent_document_id`, `source_page_url`, `document_title`, `extracted_text`, `extraction_status` (`EXTRACTED`/`OCR_REQUIRED`/`FAILED`/`NOT_APPLICABLE`), `version_number`, `is_latest`, `http_status`. |
| `monitor_runs` | Aggregate batch/manual monitoring run tracker | New in M2A. Tracks `trigger_type`, `status`, targeted/succeeded/failed/skipped counts, discovered/new/modified totals. |
| `opportunities` | Unified normalized opportunities | `UNIQUE(source_id, external_id)`, preserves `first_seen_at`, updates `last_seen_at`. |
| `notification_versions` | Append-only version history for government notifications | `UNIQUE(opportunity_id, version_number)`. |
| `candidate_profiles`, `candidate_skills`, `resumes` | Editable candidate profile, skills, and resumes | No hardcoded PII. |
| `eligibility_rules`, `exam_events`, `job_matches`, `applications`, `alerts`, `agent_runs`, `audit_events` | Core matching, schedule, tracker, alert, and audit tables | Preserved intact from Milestone 1. |
