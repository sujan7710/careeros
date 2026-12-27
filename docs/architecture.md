# CAREEROS Architecture

CAREEROS is a modular monorepo built around strict separation of concerns, source provenance preservation, immutable document archiving, and zero fabricated data.

## Ingestion & Monitoring Data Flow (Milestone 2A)

```
Source Registry (`sources`)
        ↓
Scheduler (Celery Beat) / Manual API (`POST /sources/{id}/check`, `/monitor/run`)
        ↓
IngestionService (`app/services/ingestion_service.py`)
        ↓
Collector Registry → Greenhouse / Lever / OfficialGovernmentPortalCollector
        ↓
SafeHttpClient (`robots.txt` check · rate delay · bounded retries · 429 Retry-After · 403 stop)
        ↓
HTTP Validation → ContentAddressedStorage (SHA-256 on disk) → PDF Extraction (`OCR_REQUIRED` if blank)
        ↓
RawDocument (immutable version chain) + Opportunity Deduplication (`source_id`, `external_id`)
        ↓
SourceCheck Result + AuditEvent + MonitorRun Aggregate
```

## Key Principles

1. **Shared Orchestrator Across Every Trigger**
   - Manual API routes, CLI scripts, and Celery tasks all call `IngestionService`. No ingestion logic is duplicated inside API routes.
2. **Safe & Respectful Fetching**
   - Descriptive `User-Agent`, per-source request delay, `robots.txt` inspection (conservative stop if unavailable), bounded retries with exponential backoff, HTTP 429 `Retry-After` handling, and zero bypass attempts for HTTP 403, CAPTCHA, or auth walls.
3. **Immutable Provenance & Failure Isolation**
   - Raw bytes stored once per SHA-256 digest in `data/raw_documents/{xx}/{sha256}.{ext}`.
   - Changed documents at the same URL create new `RawDocument` versions linked via `parent_document_id` and `version_number` with previous rows marked `is_latest = false`.
   - Failed checks record error metadata on `source_checks` and **never** close or deactivate existing opportunities.
4. **No Fabricated Data**
   - Private salaries default to `PAY_NOT_DISCLOSED`. Remote status and deadlines are never inferred from titles or prose.
   - Empty/scanned PDFs are explicitly marked `OCR_REQUIRED`.
