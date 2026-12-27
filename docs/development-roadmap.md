# Development Roadmap

## Milestone 1 — Foundation & Architecture (Current)
- Monorepo layout (`backend/`, `frontend/`, `docs/`, `scripts/`).
- Docker Compose configuration for PostgreSQL 16 and Redis 7.
- Complete 15-table SQLAlchemy 2.0 schema and initial Alembic migration.
- FastAPI v1 core endpoints (`/health`, `/sources`, `/opportunities`, `/dashboard/summary`, `/profile`).
- Structured JSON logging, request-ID middleware, and centralized error handling.
- Collector interfaces and parsers for Greenhouse and Lever public APIs.
- Responsive React + TypeScript + Tailwind SaaS shell with 7 pages and editable Candidate Profile.
- Automated backend tests (Pytest) and frontend utility tests (Vitest).

## Milestone 2 — Source Ingestion & Verification Pipeline
- Seed initial curated `sources` registry (verified Greenhouse/Lever boards + official govt portals).
- Implement persistence orchestrator (`raw_documents` SHA-256 deduplication, `source_checks` logging, `opportunities` upsert, `notification_versions` append-only diffing).
- Add `robots.txt` check helper and per-source token-bucket rate limiter.
- Add Celery + Redis scheduled polling jobs.
- Add PDF archiving and metadata extraction for official government notifications.
- Wire Application Tracker CRUD endpoints (`/api/v1/applications`).

## Milestone 3 — Eligibility Engine, Alerts & Daily Digest
- Deterministic eligibility evaluator against `eligibility_rules` (age cutoff, nationality, domicile, degree, CGPA, graduation date window).
- Automated deadline alerts (urgent 7-day / configurable window) and daily digest generator.
- Admit-card, corrigendum, and result change notifications.

## Milestone 4 — Resume Intelligence & Agentic AI (Optional)
- Resume upload, parsing, and version management (`resumes` table).
- `pgvector` semantic similarity search where justified.
- LangGraph workflow orchestration with strict provider abstraction and `agent_runs` logging.
- Keep verified source facts strictly separated from LLM advisory output.

