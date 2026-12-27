#!/usr/bin/env bash
set -euo pipefail

BACKUP_FILE="${1:?Usage: restore_postgres.sh <backup.dump> <target_db> --confirm}"
TARGET_DB="${2:?Usage: restore_postgres.sh <backup.dump> <target_db> --confirm}"
CONFIRM="${3:-}"
CONTAINER="${POSTGRES_CONTAINER:-careeros-prod-postgres}"
USER="${POSTGRES_USER:-careeros}"

if [[ "$CONFIRM" != "--confirm" ]]; then
  echo "Refusing destructive restore without --confirm flag." >&2
  exit 1
fi

if [[ -f "${BACKUP_FILE}.sha256" ]]; then
  sha256sum -c "${BACKUP_FILE}.sha256"
fi

docker exec -i "$CONTAINER" pg_restore -U "$USER" -d "$TARGET_DB" --no-owner --no-acl < "$BACKUP_FILE"
echo "[CAREEROS] Restore completed cleanly into $TARGET_DB."

