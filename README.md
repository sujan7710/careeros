# CAREEROS — Unified Career Intelligence & Opportunity Monitoring Platform

CAREEROS collects, verifies, archives, deduplicates, and monitors private-sector job opportunities and Indian government recruitment & examination notifications (**All India** and **Tamil Nadu**), with strict provenance tracking and zero fabricated data.

> **Status:** Complete **fresher-first** career intelligence platform (M1–M9.2 + Fresher-First Expansion) — deterministic eligibility, single-owner Argon2id auth + CSRF, application tracker, intelligent alerts (incl. fresher/internship/grad-programme notifications) & IST daily digest, resume intelligence & explainable skill gaps, LangGraph AI Career Assistant (`LLM_PROVIDER=none` fallback + atomic approvals), multi-sector ATS ingestion (Greenhouse, Lever, Ashby, SmartRecruiters), free attribution-preserving remote portals (Jobicy, Himalayas, Arbeitnow, RemoteOK), official government parsers (SBI, UPSC, TNPSC), 21-department taxonomy, description-verified fresher/internship classification, honest application-link labeling, fresher-first matching weights (25/20/15/15/10/10/5), production Docker Compose, backup/restore scripts, SSRF guard, and security hardening.

## Quick Start (Windows PowerShell)

### 1. Environment Configuration
```powershell
cd c:\Users\sujan\careeros
Copy-Item .env.example .env
```

### 2. Start PostgreSQL 16 & Redis 7
```powershell
docker compose up -d postgres redis
docker compose ps
```

### 3. Apply Migrations & Seed Sources
```powershell
cd c:\Users\sujan\careeros\backend
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe ..\scripts\seed_sources.py
```

### 4. Start API Server
```powershell
cd c:\Users\sujan\careeros\backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```
- Swagger UI: http://localhost:8000/docs
- Health check: http://localhost:8000/api/v1/health

### 5. Start Celery Worker & Beat Scheduler (optional, separate terminals)
```powershell
# Worker (Windows uses --pool=solo)
cd c:\Users\sujan\careeros\backend
.\.venv\Scripts\celery.exe -A app.workers.celery_app worker --loglevel=info --pool=solo

# Beat Scheduler (daily monitoring at 02:30 UTC / 08:00 IST)
cd c:\Users\sujan\careeros\backend
.\.venv\Scripts\celery.exe -A app.workers.celery_app beat --loglevel=info
```

### 6. Start Frontend Dashboard
```powershell
cd c:\Users\sujan\careeros\frontend
npm install
npm run dev
```
Open http://localhost:5173.

## Running Tests
```powershell
# Backend (Pytest)
cd c:\Users\sujan\careeros\backend
.\.venv\Scripts\python.exe -m pytest -v

# Frontend (Typecheck, Vitest & Build)
cd c:\Users\sujan\careeros\frontend
npm run typecheck; npm test; npm run build
```

## API Endpoints (`/api/v1`)

| Group | Method & Path | Description |
| --- | --- | --- |
| Health | `GET /health` | API + database readiness probe |
| Sources | `GET /sources`, `GET /sources/{id}` | List/retrieve configured sources |
| Sources | `POST /sources`, `PATCH /sources/{id}` | Register or update source settings |
| Sources | `POST /sources/{id}/check`, `GET /sources/{id}/checks` | Manual check trigger & history |
| Monitor | `POST /monitor/run`, `GET /monitor/runs`, `GET /monitor/status` | Batch monitoring runs & health |
| Documents | `GET /documents`, `GET /documents/{id}`, `GET /documents/{id}/versions` | Archived docs & immutable versions |
| Opportunities | `GET /opportunities`, `GET /opportunities/{id}` | Normalized jobs & exams |
| Dashboard | `GET /dashboard/summary` | KPI totals & recent monitoring activity |
| Profile | `GET /profile`, `PUT /profile` | Editable candidate profile |

## Documentation
- [Architecture](docs/architecture.md)
- [Database Design](docs/database-design.md)
- [Source Registry](docs/source-registry.md)
- [Development Roadmap](docs/development-roadmap.md)
- [Deployment Guide](docs/DEPLOYMENT.md)
- [Production Environment](docs/PRODUCTION_ENVIRONMENT.md)
- [Backup & Recovery](docs/BACKUP_AND_RECOVERY.md)
- [Security Controls](docs/SECURITY.md)
- [Monitoring & Metrics](docs/MONITORING.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
