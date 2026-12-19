# Deployment

This project has three ways to run, which differ in what is shared and what is managed for you.

| | Local development | Single server | Distributed |
|---|---|---|---|
| Where it runs | one machine, you | one virtual machine | several machines or managed services |
| Database | PostgreSQL on the machine | PostgreSQL on the machine, backed up | managed PostgreSQL, replicas |
| Broker | Redis on the machine, or `CELERY_EAGER=1` | Redis on the machine | managed Redis |
| Originals | local encrypted directory | local encrypted directory with backups | S3-compatible bucket with lifecycle rules |
| API and workers | started by hand | systemd services behind nginx with TLS | several API replicas behind a load balancer; workers scaled per queue |
| Frontend | `npm run dev` | `npm run build`, served by nginx | static files on a CDN or object storage |
| Suitable for | building and testing | a team of tens, a few thousand documents a day | larger volumes, once measured |

## Local development

Follow `docs/install-ubuntu.md`. Set `CELERY_EAGER=1` if you don't want Redis and a worker. Never use development
settings with real documents.

## Single server (outline)

1. Install the packages in `docs/install-ubuntu.md`. Put the project in `/opt/documents`, with a virtual environment in
   `/opt/documents/.venv`.
2. Set `ENVIRONMENT=production`, `JWT_SECRET`, `FILE_ENCRYPTION_KEY`, the PostgreSQL URL and `CORS_ORIGINS` in an
   environment file readable only by the service user.
3. Run `alembic upgrade head` once.
4. Create two systemd services. Each runs as a non-root user and loads the environment file:
   - API: `uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 2`
   - Worker: `celery -A app.workers.celery_app worker -Q interactive,bulk --concurrency 2`
5. Build the frontend with `npm run build`. Serve `frontend/dist` with nginx, and proxy `/api/` to the API.
6. Terminate TLS in nginx. Back up PostgreSQL and the storage directory every day, and copy `FILE_ENCRYPTION_KEY`
   to a second, separate place.

The API has two worker processes here. Each one has its own login-throttle counter (see `docs/security.md`).

## Distributed (outline)

- API: stateless containers or processes behind a load balancer, with the login throttle moved to Redis.
- Workers: separate deployments for the `interactive` and `bulk` queues, scaled on queue length. OCR is CPU-heavy,
  so OCR workers need more cores than the rest.
- PostgreSQL: a managed service with a replica for reads. Partitioning `documents` and `classifications` by tenant or
  by month is the next step when the tables get large.
- Storage: an S3-compatible bucket with server-side encryption and lifecycle rules for originals.
- Observability: centralized logs, metrics for queue length and job duration, and alerts. None of these are built into
  this project.
- Secrets: a secrets manager for `JWT_SECRET`, `FILE_ENCRYPTION_KEY` and the database password.

## What it would take to approach 1 million documents a day

The figures below are arithmetic from stated assumptions. They are not measurements. Replace each assumption with
your own data before you size anything.

| Quantity | Calculation | Result |
|---|---|---|
| Average arrival rate | 1,000,000 / 86,400 s | about 11.6 documents per second |
| Peak arrival rate (assumed 5x average) | 11.6 x 5 | about 58 documents per second |
| Pages per document (assumed) | | 3 |
| OCR time per page (assumed, CPU) | | 2 seconds |
| CPU time per document with OCR | 3 x 2 s | 6 CPU-seconds |
| CPU needed on average | 11.6 x 6 | about 70 cores |
| CPU needed at peak | 58 x 6 | about 350 cores |
| Raw originals per day (assumed 200 KB each) | 1,000,000 x 200 KB | about 200 GB before encryption |
| Extracted text per day (assumed 5 KB each) | 1,000,000 x 5 KB | about 5 GB |

Two conclusions follow from these assumptions. OCR dominates the cost: at this volume, most of the compute goes to
Tesseract, so PDFs with a text layer are much cheaper to process. And the storage needs lifecycle rules from the
start. Measure the real OCR time per page on your hardware before you buy anything. The L0 path, which needs no OCR,
was measured at a 12 ms median on one machine (see `docs/benchmarks.md`). That number doesn't include OCR, the LLM,
network time or database load under concurrency.

## Production checklist

See the checklist at the end of `docs/security.md`.

## Operations checklist (added in the hardening pass)

- Readiness: point the load balancer at `GET /health/ready`, and liveness at `GET /health/live`.
- Logging: production uses JSON lines on stderr. Ship them to your log store.
- Malware scanning: run clamd beside the API, set `CLAMAV_HOST` and `CLAMAV_PORT`, and keep signatures updated.
- Scheduling: run `celery -A app.workers.celery_app beat` as its own process.
- Backups: schedule `scripts/backup.py create`, verify each backup, and keep `FILE_ENCRYPTION_KEY` in a secrets manager. See `docs/operations.md`.
- CI: `.github/workflows/ci.yml` runs both test suites and the frontend build.
