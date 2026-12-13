#!/bin/sh
set -eu

if [ "${COMPUTECREDIT_MODE:-}" = "production" ]; then
  if [ -z "${APPLICATION_DATABASE_URL:-}" ]; then
    echo "APPLICATION_DATABASE_URL is required in production" >&2
    exit 1
  fi
  if [ -z "${MIGRATION_DATABASE_URL:-}" ]; then
    echo "MIGRATION_DATABASE_URL is required in production" >&2
    exit 1
  fi
  app_user=$(DATABASE_URL="$APPLICATION_DATABASE_URL" python -c 'from sqlalchemy.engine import make_url; import os; print(make_url(os.environ["DATABASE_URL"]).username or "")')
  migration_user=$(DATABASE_URL="$MIGRATION_DATABASE_URL" python -c 'from sqlalchemy.engine import make_url; import os; print(make_url(os.environ["DATABASE_URL"]).username or "")')
  if [ -z "$app_user" ] || [ -z "$migration_user" ] || [ "$app_user" = "$migration_user" ]; then
    echo "Production migration and application database URLs must use distinct named roles" >&2
    exit 1
  fi
  if ! APPLICATION_DATABASE_URL="$APPLICATION_DATABASE_URL" MIGRATION_DATABASE_URL="$MIGRATION_DATABASE_URL" python -c 'import os; from sqlalchemy.engine import make_url; app=make_url(os.environ["APPLICATION_DATABASE_URL"]); migration=make_url(os.environ["MIGRATION_DATABASE_URL"]); raise SystemExit(0 if app.get_backend_name() == migration.get_backend_name() == "postgresql" and app.database and app.database == migration.database else 1)' 2>/dev/null; then
    echo "Production migration and application URLs must target the same PostgreSQL database" >&2
    exit 1
  fi
  export DATABASE_URL="$APPLICATION_DATABASE_URL"
fi

if [ -n "${MIGRATION_DATABASE_URL:-}" ]; then
  DATABASE_URL="$MIGRATION_DATABASE_URL" alembic upgrade head
else
  alembic upgrade head
fi

WORKERS="${UVICORN_WORKERS:-1}"
GRACEFUL_TIMEOUT="${UVICORN_GRACEFUL_TIMEOUT:-30}"
case "$WORKERS" in
  ''|*[!0-9]*|0)
    echo "UVICORN_WORKERS must be a positive integer" >&2
    exit 1
    ;;
esac

exec uvicorn apps.api.main:app \
  --host 0.0.0.0 \
  --port 8000 \
  --workers "$WORKERS" \
  --proxy-headers \
  --timeout-graceful-shutdown "$GRACEFUL_TIMEOUT"
