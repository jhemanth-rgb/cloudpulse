#!/usr/bin/env bash
set -euo pipefail

# Stage 9 verification helper: runs backend lint/types/security/CVEs/tests & frontend checks inside Docker.

echo "==> Running backend checks..."
docker compose exec -T -e ENVIRONMENT=test backend pytest -v
docker compose exec -T backend ruff check app tests
docker compose exec -T backend ruff format --check app tests
docker compose exec -T backend bandit -r app -ll
docker compose exec -T backend mypy app
docker compose exec -T backend python -m pip_audit --skip-editable -s osv

echo "==> Running frontend checks..."
docker build --target builder -t cloudpulse-frontend-check ./frontend
docker run --rm cloudpulse-frontend-check sh -c "npx tsc --noEmit && npm run lint && npm audit --omit=dev --audit-level=high"

echo "==> All Stage 9 checks passed."
