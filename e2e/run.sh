#!/usr/bin/env bash
# Starts the real stack (migrated database, admin, built frontend, API) and runs the browser test against it.
set -u
cd "$(dirname "$0")/.."
pg_isready -h 127.0.0.1 -p 5432 >/dev/null 2>&1 || { service postgresql start >/dev/null 2>&1; sleep 3; }
redis-cli ping >/dev/null 2>&1 || redis-server --daemonize yes >/dev/null
export DATABASE_URL="postgresql+psycopg://dcc:dcc-test-pass@127.0.0.1:5432/documents_e2e" STORAGE_DIR=/tmp/e2e-storage ENVIRONMENT=development
# A fresh database every run, so the test always starts from empty. Row-level security applies (PostgreSQL).
su postgres -c "psql -qc 'DROP DATABASE IF EXISTS documents_e2e;'" && su postgres -c "psql -qc 'CREATE DATABASE documents_e2e OWNER dcc;'"
export JWT_SECRET="e2e-secret-value-that-is-long-enough-1234567890" CELERY_EAGER=1 RATE_LIMIT_BACKEND=memory
export CORS_ORIGINS="http://localhost:5173" MALWARE_SCAN=off AUTH_MODE=open
rm -rf /tmp/e2e-storage
alembic upgrade head > /tmp/e2e-migrate.log 2>&1 || { echo "migration failed"; exit 1; }
(cd frontend && VITE_API_URL=http://localhost:8000 npm run build > /tmp/e2e-build.log 2>&1) || { echo "frontend build failed"; exit 1; }
uvicorn app.main:app --host 127.0.0.1 --port 8000 > /tmp/e2e-api.log 2>&1 &
API_PID=$!
( cd frontend && exec npx vite preview --host localhost --port 5173 --strictPort > /tmp/e2e-preview.log 2>&1 ) &
PREVIEW_PID=$!
for i in $(seq 1 40); do
  curl -s -m 2 http://127.0.0.1:8000/health/live >/dev/null && curl -s -m 2 http://localhost:5173 >/dev/null && break
  sleep 1
done
(cd e2e && APP_URL=http://localhost:5173 API_URL=http://localhost:8000 E2E_EMAIL=e2e@e2e.test E2E_PASSWORD=e2e-pass-123-x timeout 240 node e2e.mjs)
RC=$?
if [ $RC -eq 0 ]; then (cd e2e && APP_URL=http://localhost:5173 E2E_EMAIL=e2e@e2e.test E2E_PASSWORD=e2e-pass-123-x timeout 200 node a11y.mjs); fi
if [ $RC -eq 0 ]; then (cd e2e && APP_URL=http://localhost:5173 E2E_EMAIL=e2e@e2e.test E2E_PASSWORD=e2e-pass-123-x timeout 200 node keyboard.mjs); RC=$?; fi
kill $API_PID $PREVIEW_PID 2>/dev/null
exit $RC
