#!/usr/bin/env bash
set -euo pipefail

# Non-destructive PostgreSQL backup & isolated restore-verification drill for CLOUDPULSE.
# Usage:
#   ./scripts/backup_and_restore.sh          # Docker Postgres backup + temp DB restore test
#
# Never drops or overwrites the live database or Docker volumes.

BACKUP_DIR="${BACKUP_DIR:-/tmp/cloudpulse-backups}"
mkdir -p "$BACKUP_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DUMP_FILE="${BACKUP_DIR}/cloudpulse-${STAMP}.dump"
RESTORE_DB="cloudpulse_restore_verify"

PG_CONTAINER="${PG_CONTAINER:-cloudpulse-postgres}"
PG_OWNER="${POSTGRES_OWNER_USER:-cloudpulse_owner}"
PG_LIVE_DB="${POSTGRES_DB:-cloudpulse}"

# Optional external direct PostgreSQL source (e.g., Neon MIGRATION_DATABASE_URL without +asyncpg)
# Rejects -pooler endpoints because pg_dump requires a direct non-pooled session.
SOURCE_DATABASE_URL="${SOURCE_DATABASE_URL:-}"

echo "==> [1/4] Creating compressed custom-format PostgreSQL dump: ${DUMP_FILE}"
if [[ -n "$SOURCE_DATABASE_URL" ]]; then
  if [[ "$SOURCE_DATABASE_URL" == *"-pooler"* ]]; then
    echo "ERROR: SOURCE_DATABASE_URL must be a direct non-pooled endpoint (without '-pooler')." >&2
    exit 1
  fi
  LIBPQ_URL="${SOURCE_DATABASE_URL/postgresql+asyncpg:\/\//postgresql://}"
  docker exec "$PG_CONTAINER" pg_dump "$LIBPQ_URL" -Fc > "$DUMP_FILE"
else
  docker exec "$PG_CONTAINER" pg_dump -U "$PG_OWNER" -d "$PG_LIVE_DB" -Fc > "$DUMP_FILE"
fi
ls -lh "$DUMP_FILE"
shasum -a 256 "$DUMP_FILE" > "${DUMP_FILE}.sha256"
echo "==> [1/4] Checksum written: $(cat "${DUMP_FILE}.sha256")"

echo "==> [2/4] Provisioning isolated temporary database '${RESTORE_DB}'..."
docker exec "$PG_CONTAINER" psql -U "$PG_OWNER" -d postgres -v ON_ERROR_STOP=1 \
  -c "DROP DATABASE IF EXISTS ${RESTORE_DB};" \
  -c "CREATE DATABASE ${RESTORE_DB} OWNER ${PG_OWNER};"

echo "==> [3/4] Restoring backup into '${RESTORE_DB}' and verifying schema + RLS integrity..."
docker exec -i "$PG_CONTAINER" pg_restore -U "$PG_OWNER" -d "$RESTORE_DB" --no-owner --role="$PG_OWNER" < "$DUMP_FILE"

VERIFY_OUTPUT=$(docker exec "$PG_CONTAINER" psql -U "$PG_OWNER" -d "$RESTORE_DB" -At -c "
  SELECT
    (SELECT COUNT(*) FROM organizations) || ',' ||
    (SELECT COUNT(*) FROM users) || ',' ||
    (SELECT COUNT(*) FROM canonical_cost_records) || ',' ||
    (SELECT COUNT(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relrowsecurity AND c.relforcerowsecurity) || ',' ||
    (SELECT version_num FROM alembic_version LIMIT 1);
")
echo "==> [3/4] Restored counts (orgs,users,records,force_rls_tables,alembic_head): ${VERIFY_OUTPUT}"

echo "==> [4/4] Cleaning up temporary database '${RESTORE_DB}' (live DB untouched)..."
docker exec "$PG_CONTAINER" psql -U "$PG_OWNER" -d postgres -v ON_ERROR_STOP=1 \
  -c "DROP DATABASE IF EXISTS ${RESTORE_DB};"

echo "==> Backup & isolated restore verification completed cleanly: ${DUMP_FILE}"
