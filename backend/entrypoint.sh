#!/usr/bin/env bash
set -euo pipefail

if [ "${RUN_MIGRATIONS_ON_STARTUP:-false}" = "true" ]; then
  echo "Bootstrapping runtime database role..."
  python -m app.core.bootstrap_roles --phase pre
  echo "Running Alembic migrations..."
  alembic upgrade head
  echo "Applying runtime role privileges..."
  python -m app.core.bootstrap_roles --phase post
fi

exec "$@"
