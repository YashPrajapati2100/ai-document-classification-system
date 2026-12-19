# Architecture

## Components

```
   Browser (React, TypeScript, Vite)
        |  HTTPS, JSON, bearer token in the Authorization header
        v
   FastAPI API under /api/v1   ---- authentication, roles, tenant checks, validation
        |                    \
        |  job id only        \  SQL (SQLAlchemy 2)
        v                      v
   Redis (Celery broker) --> Celery workers --> PostgreSQL
                                |                 documents, classifications, feedback,
                                |                 categories, model versions, jobs, audit
                                v
                         Encrypted originals: local disk (development) or S3-compatible storage
```

| Module | Responsibility |
|---|---|
| `app/main.py` | HTTP routes under `/api/v1`, request and response shapes |
| `app/services.py` | Upload handling, the processing job, accounts, reviews, training and activation |
| `app/ml.py` | Text extraction, L0 rules, L1 model, L2 provider interface, routing and the cascade |
| `app/ocr.py` | OpenCV preprocessing and Tesseract calls |
| `app/storage.py` | Storage abstraction (local and S3) and per-tenant encryption |
| `app/security.py` | Argon2 password hashing, JWT, roles, login throttling |
| `app/models.py` | SQLAlchemy models |
| `app/workers/` | Celery application and the processing task |
| `app/migrations.py`, `migrations/` | Alembic schema migrations |
| `frontend/src/` | Screens, API client, authentication context |

## Processing one upload

1. `POST /api/v1/documents` checks that the file isn't empty and is within the size limit.
2. The SHA-256 of the file is computed. If the tenant already has that file, the existing document is returned with
   `duplicate: true`.
3. The original is encrypted and written to storage. The document is created with status `queued`, and a
   processing job is created.
4. The job's ID goes to the Redis queue `interactive` (single uploads) or `bulk` (bulk uploads). No file contents travel through the queue. If Redis refuses the message, the upload is still saved, the job stays queued, and the failed attempt is recorded on the job. A periodic sweep (Celery beat, every 60 seconds) dispatches any job that never reached the queue, so nothing is stuck.
5. A worker claims the job with one conditional database update. Only a queued job can be claimed, or a running job whose worker has been silent for 15 minutes. A job that is finished, or held by another live worker, is left alone, so a job delivered twice runs once.
6. The worker decrypts the original, checks its format from its signature bytes, and extracts the text. Pages
   without a text layer are OCR'd.
7. The classification cascade runs (see `docs/classification.md`). The text, label, confidence, evidence, reason and
   stage history are stored, and the status becomes `auto`, `review` or `unknown`.
8. The job becomes `succeeded`, or `failed`. A failure shows its reason when the reason is safe to show (unsupported file types, OCR problems) and a generic message otherwise. The traceback goes to the worker log. The client polls
   `GET /api/v1/documents/{id}` until the status is final.

Run separate worker pools for the two queues, so a large bulk batch can't delay single uploads.

## Tenancy

Every table that holds customer data has a `tenant_id` column. The tenant comes from the verified token, never from
the request body. Each query filters on the caller's tenant, and a document, job, category or model version from
another tenant returns 404. Storage paths include the tenant ID, and encryption keys are derived per tenant. The
checks are covered by `tests/test_isolation.py`, `tests/test_admin.py`, `tests/test_jobs.py` and
`tests/test_workflow.py`.

## Scaling

The API is stateless apart from the login-throttling counter, so several API processes can run behind a load balancer.
The login throttle must move to Redis before that is done (see `docs/security.md`). Workers scale horizontally
with the queue. `docs/deployment.md` gives the sizing arithmetic and the parts that have not been measured.
