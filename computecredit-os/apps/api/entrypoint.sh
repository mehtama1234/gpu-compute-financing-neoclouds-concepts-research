#!/bin/sh
set -eu

if [ -n "${MIGRATION_DATABASE_URL:-}" ]; then
  DATABASE_URL="$MIGRATION_DATABASE_URL" alembic upgrade head
else
  alembic upgrade head
fi

exec uvicorn apps.api.main:app --host 0.0.0.0 --port 8000
