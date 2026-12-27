#!/usr/bin/env bash
set -euo pipefail

CONTAINER="${POSTGRES_CONTAINER:-careeros-prod-postgres}"
DB="${POSTGRES_DB:-careeros}"
USER="${POSTGRES_USER:-careeros}"
BACKUP_DIR="${BACKUP_DIR:-backups}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"

mkdir -p "$BACKUP_DIR"
TS="$(date -u +%Y%m%d_%H%M%S)"
OUT="${BACKUP_DIR}/careeros_${DB}_${TS}.dump"

docker exec "$CONTAINER" pg_dump -U "$USER" -d "$DB" -Fc --no-owner --no-acl > "$OUT"
test -s "$OUT"
sha256sum "$OUT" > "${OUT}.sha256"
find "$BACKUP_DIR" -name "careeros_${DB}_*.dump*" -mtime "+${RETENTION_DAYS}" -delete
echo "[CAREEROS] Backup OK: $OUT"

