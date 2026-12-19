# Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| API won't start: "JWT_SECRET must be set when ENVIRONMENT=production" | production mode without a secret | set `JWT_SECRET` (see the install guide), or use `ENVIRONMENT=development` for local work |
| API won't start: "FILE_ENCRYPTION_KEY must be set when ENVIRONMENT=production" | production mode without the file key | generate a key and set `FILE_ENCRYPTION_KEY` |
| A document that exists returns 404 "File not found" on download | the encryption key changed, the stored file was modified, or the file is missing | restore the original `FILE_ENCRYPTION_KEY`. Files encrypted with another key can't be read |
| Jobs end as failed with "Processing failed. An operator can retry this job." | an unexpected error during processing | the traceback is in the worker log under "Processing failed for job N". Fix the cause, then retry with `POST /api/v1/jobs/{id}/retry` |
| Uploads stay `queued` | no worker is running, or it listens to the wrong queue | start the worker with `-Q interactive,bulk` |
| Processing doesn't start, or the API log shows a Redis connection error | Redis isn't running | `redis-cli ping` should answer `PONG`. Start Redis with `sudo systemctl start redis-server`, or set `CELERY_EAGER=1` for local use |
| Scanned documents fail with "Tesseract OCR is not installed" | Tesseract is missing | `sudo apt install tesseract-ocr tesseract-ocr-eng`, then retry the job |
| OCR text is poor | a low-resolution, skewed or blurred scan | rescan at 300 dpi, straight and sharp. The pipeline is tuned for printed text |
| "password authentication failed" for PostgreSQL | wrong user or password in `DATABASE_URL` | check the URL, then reset the password with `ALTER USER` |
| Tests stop with "TEST_DATABASE_URL must name a database whose name contains 'test'" | the test database name has no "test" in it | use `documents_test`. The suite drops and recreates its schema |
| Browser shows a CORS error | the frontend's origin isn't allowed | add the origin to `CORS_ORIGINS` and restart the API |
| Every request returns 401 after a restart | `JWT_SECRET` is random per process and was not set | set `JWT_SECRET` in `.env` and keep it |
| Sign-in returns 429 | ten failed attempts within 15 minutes | wait 15 minutes, or restart the API process (with `RATE_LIMIT_BACKEND=memory` the counter is per process; with `redis` it is shared) |
| Training returns 409 "Need at least 3 examples in each of 2 or more categories" | too few reviewed documents, or fewer than two categories | review more documents: at least three in each category, and at least two categories |
| A newly trained model isn't used | training never activates a model | review its metrics, then `POST /api/v1/model/versions/{n}/activate` |
| The live integration test in `npm test` can't start the backend | `python3` lacks the backend requirements | `PYTHON=/path/to/.venv/bin/python npm test` |
| Frontend build or tests behave oddly | a different Node version | use Node 22, the version this project was tested with |
| `alembic upgrade head` fails on an older database | the database predates the baseline migration | create a new database. Development data isn't migrated |
| A document ends as failed with reason "Unsupported file type: ..." | the file's type isn't supported | convert it to PDF, PNG, JPEG, DOCX, TXT, CSV, JSON or EML |
| Uploads stay `queued` after Redis was down | the recovery sweep isn't running | start Celery beat: `celery -A app.workers.celery_app beat`. It re-dispatches queued jobs every 60 seconds |
| Activating a model returns 409 about a checksum | the artifact file changed after training | retrain. Never edit model artifacts by hand |
| Activating a model returns 409 about categories that no longer exist | the taxonomy changed after training | retrain on the current categories |
