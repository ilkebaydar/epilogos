#!/usr/bin/env bash
# Render start for cloud mode (Enes, WBS-12.2).
#
# Render's free tier has no background worker, so one web service runs both the API (uvicorn)
# and an embedded Celery worker (Project Plan §1.1). If either process stops, the other is
# stopped too and the script exits non-zero, so Render restarts the whole service.
# Works with bash 3.2 (macOS, tests) and bash 5 (the Docker image).
set -euo pipefail

# Render's connection string is postgres:// or postgresql://; the app's async engine needs
# the asyncpg driver in the URL.
normalize_database_url() {
  local url="$1"
  case "$url" in
    postgres://*) echo "postgresql+asyncpg://${url#postgres://}" ;;
    postgresql://*) echo "postgresql+asyncpg://${url#postgresql://}" ;;
    *) echo "$url" ;;
  esac
}

main() {
  DATABASE_URL="$(normalize_database_url "${DATABASE_URL:-}")"
  export DATABASE_URL

  if [ -f alembic.ini ]; then
    alembic upgrade head
  fi

  # One queue, one task at a time (CONTRACTS §2.7). The solo pool keeps a single process
  # within the 512 MB of the free instance.
  celery -A app.workers.celery_app worker -Q heavy -c 1 --pool=solo --loglevel=info &
  local worker=$!
  uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-10000}" &
  local web=$!

  trap 'kill "$worker" "$web" 2>/dev/null || true' TERM INT
  while kill -0 "$worker" 2>/dev/null && kill -0 "$web" 2>/dev/null; do
    sleep 1
  done
  kill "$worker" "$web" 2>/dev/null || true
  wait 2>/dev/null || true
  echo "render-start: the API or the worker stopped; exiting so Render restarts the service" >&2
  exit 1
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  main "$@"
fi
