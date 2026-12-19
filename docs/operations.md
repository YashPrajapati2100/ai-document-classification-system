# Operations runbook

## Health checks

- `GET /health/live` answers 200 while the process runs. Use it for container liveness.
- `GET /health/ready` checks the database (`SELECT 1`) and the queue (a Redis ping, unless `CELERY_EAGER=1`). It answers 200 when both are fine and 503 otherwise. Use it for load-balancer readiness.

## Logs

- `LOG_FORMAT=json` (the default in production) writes one JSON object per line: time, level, logger, message, and an exception field when there is one. `LOG_FORMAT=text` is for development. `LOG_LEVEL` sets the threshold (INFO by default).
- Processing failures log the traceback as `Processing failed for job N`. Upload rejections and scanner problems are logged by `app.scanner`.
- Logs don't contain file contents. Malware signatures are logged, and the user is told only that the file was rejected.

## Malware scanning

- `MALWARE_SCAN=required` (the default in production) sends each upload to a ClamAV daemon (`CLAMAV_HOST`, `CLAMAV_PORT`, `CLAMAV_TIMEOUT`) before it is stored.
- An infected file is refused with 422 and recorded in the audit log as `upload_rejected`. A scanner that is unreachable or gives an unexpected answer causes a 503, so nothing is stored unscanned. The system fails closed.
- Install and keep ClamAV's signatures current on the host (`freshclam`). This project tests the protocol against a fake clamd. It does not ship or test real signature databases.

## Backups and restore

Create a backup (run it on a schedule, for example from cron):

```bash
python scripts/backup.py create --out /var/backups/documents
```

Each run writes a folder named by the UTC time. It holds the database (`database.sqlite3` for SQLite, or a `pg_dump` custom-format file `database.dump` for PostgreSQL), `storage.tar.gz`, and `manifest.json` with a SHA-256 for each file. The archive leaves out the development key file `.file_key`.

Verify a backup before relying on it:

```bash
python scripts/backup.py verify /var/backups/documents/<timestamp>
```

Restore procedure:

1. Restore `FILE_ENCRYPTION_KEY` from the secrets manager. Without it, the stored originals can't be decrypted.
2. Stop the API and the workers.
3. For PostgreSQL: `pg_restore --clean --if-exists --no-owner -d "$DATABASE_NAME" database.dump`. For SQLite: copy `database.sqlite3` over the database file.
4. Extract the storage archive into the parent of the storage directory: `tar -xzf storage.tar.gz -C /srv/documents`. The archive's top folder is `storage`.
5. Start the API and the workers. Check `GET /health/ready`.

The restore steps for SQLite and the archive layout are exercised by the backup test suite. A full restore drill against a production-size database has not been run.

## Recovery sweep

Celery beat runs `documents.recover` every 60 seconds. It dispatches jobs that were saved but never reached Redis, and reclaims jobs whose worker went silent for 15 minutes. Run beat as its own process:

```bash
celery -A app.workers.celery_app beat --loglevel=info
```

Without beat, uploads accepted during a Redis outage stay queued until someone dispatches them.

## Concurrency

Eight workers racing for one job process it once. The claim is a single conditional update, and `tests/test_concurrency.py` checks it against the live database.

## Monitoring suggestions

This project exposes the signals below. It doesn't ship a metrics stack. Configure your own collector to watch them:

- readiness failures (`/health/ready` returning 503),
- queue depth and the age of the oldest queued job (from `GET /api/v1/jobs`),
- jobs in the `failed` state and their `error` text,
- `upload_rejected` audit entries (possible malware or misuse),
- 429 responses on `/api/v1/auth/login` (brute-force attempts),
- 503 responses on upload (scanner outage).

## Continuous integration

`.github/workflows/ci.yml` runs the backend suite on PostgreSQL 16 and on SQLite, with Tesseract and Redis installed, and it runs the frontend tests and production build. The workflow file is in the repository. It has not been run on GitHub from this sandbox, so verify its first run before relying on it.

## Rate limiting, sessions and evaluation (current)

- **Shared login throttle.** `RATE_LIMIT_BACKEND=redis` (the production default) keeps the failed-sign-in counter in Redis, so every API process enforces the same limit. Ten failures for one address within 15 minutes return 429. If Redis is unreachable, counting falls back to the local process and logs a warning. The limit weakens during an outage but stays in force. `tests/test_review_and_limits.py` shows two processes sharing one counter, and the fallback.
- **Sessions.** The browser session lives in an httpOnly cookie. Logout bumps the user's session version, which revokes every earlier token. Changes made with the cookie need the CSRF header (see `docs/api.md`).
- **Evaluation.** `scripts/evaluate.py labels.csv` runs the real classifier over a CSV of files and their true labels, and reports accuracy, routing counts, and the precision and coverage of automatic routing. Use it on labelled documents from your own collection. The demo files in `sample_documents/` only test the script.

## Metrics and load testing

- `GET /metrics` returns Prometheus text: documents by status, jobs by state, and the age of the oldest queued job. It is off unless `METRICS_TOKEN` is set, and the scraper must send `Authorization: Bearer <token>`.
- `scripts/loadtest.py` measures upload and end-to-end latency. Results from this project are in `docs/loadtest.md`.

## Backups with row-level security

`pg_dump` must run as a role that can read every row: a superuser, or a role with `BYPASSRLS`. Use a dedicated backup role and never grant `BYPASSRLS` to the application role. The backup test reads `TEST_BACKUP_DATABASE_URL` for this reason.

## Browser end-to-end test

`e2e/run.sh` builds the frontend, creates an empty PostgreSQL database, starts the API and the preview server, and runs `e2e/e2e.mjs` in headless Chromium. The test signs in through the form, checks the httpOnly session cookie, uploads and reviews through the screens, confirms a forged change is refused, and confirms sign-out revokes the session. It needs Node 22, PostgreSQL, and a browser (installed through npm as `@sparticuz/chromium`).

## Accessibility audit

`e2e/a11y.mjs` runs axe-core (the standard automated checker) inside headless Chromium on the signed-in screens and the public pages: sign-in, forgot password, reset password, dashboard, upload, documents, review, categories, models, audit log, and users. The latest run found 0 violations across those 11 screens. Earlier it found 15, mainly colour contrast below 4.5:1 for muted text and the default links, missing `main` landmarks on the public pages, and an unlabelled table header. Those were fixed in `frontend/src/index.css` and the affected pages.

This audit checks rendered pages for automatically detectable issues. It doesn't test keyboard-only use, screen-reader announcements, or focus order, so those still need a manual review.
