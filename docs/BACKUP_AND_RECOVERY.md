# CAREEROS Backup & Recovery Guide

## Strategy

- **Method**: Compressed logical PostgreSQL dumps via `pg_dump -Fc --no-owner --no-acl` with SHA-256 sidecar checksum files.
- **Suggested Frequency**: Daily automated backup (cron / Windows Task Scheduler) plus pre-migration manual backup.
- **Suggested Retention**: 14 days rolling (configurable via `-RetentionDays` / `RETENTION_DAYS`).
- **Suggested Targets**: RPO ≤ 24 hours, RTO ≤ 30 minutes (for single-node logical restore).
- **Point-in-Time Recovery (PITR)**: **NOT implemented** — WAL archiving is not configured.

## Scripts

### Windows PowerShell

```powershell
# Create compressed backup + SHA-256 checksum
.\scripts\backup_postgres.ps1 -Container careeros-prod-postgres -BackupDir backups -RetentionDays 14

# Restore into an EXPLICIT target database (refuses without -ConfirmRestore)
docker exec careeros-prod-postgres psql -U careeros -d postgres -c "CREATE DATABASE careeros_restore_test;"
.\scripts\restore_postgres.ps1 -BackupFile backups\<file>.dump -TargetDatabase careeros_restore_test -ConfirmRestore
```

### Linux / Bash

```bash
./scripts/backup_postgres.sh
./scripts/restore_postgres.sh backups/<file>.dump careeros_restore_test --confirm
```

## Persistent File Volumes

Database backups do **not** include uploaded resume PDFs or archived raw government notice files. Back up both Docker volumes alongside PostgreSQL:
- `resumes_data` (`/app/data/resumes`)
- `raw_documents_data` (`/app/data/raw_documents`)

