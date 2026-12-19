# Configuration

All settings are environment variables. The backend reads them when it starts; the frontend reads `VITE_API_URL` at
build or dev-server start. Copy `.env.example` to `.env` as a starting point.

| Variable | Default | Purpose |
|---|---|---|
| `ENVIRONMENT` | `development` | `production` refuses to start without `JWT_SECRET` and `FILE_ENCRYPTION_KEY` |
| `DATABASE_URL` | SQLite file `dev.db` in the project | SQLAlchemy URL. Use `postgresql+psycopg://user:pass@host/db` in practice |
| `TEST_DATABASE_URL` | none | Database for `pytest`. Its name must contain "test", because the suite drops its schema |
| `JWT_SECRET` | random per process | Signs login tokens. Set it, or every restart signs everyone out |
| `JWT_TTL_MINUTES` | `480` | Lifetime of a login token |
| `FILE_ENCRYPTION_KEY` | development key file | Base64 of 32 random bytes. Encrypts every stored original. Losing it makes the files unreadable |
| `STORAGE_BACKEND` | `local` | `local` or `s3` |
| `STORAGE_DIR` | `storage/` in the project | Local storage root, and the directory of the development key file |
| `S3_BUCKET` | none | Bucket name, required when `STORAGE_BACKEND=s3` |
| `S3_PREFIX` | `documents/` | Key prefix inside the bucket |
| `S3_ENDPOINT_URL` | empty (AWS) | Set for MinIO or another S3-compatible service |
| `S3_REGION` | empty | AWS region. Credentials come from the standard AWS environment variables |
| `MAX_UPLOAD_BYTES` | `20971520` (20 MB) | Largest accepted upload |
| `REDIS_URL` | `redis://127.0.0.1:6379/0` | Celery broker |
| `CELERY_EAGER` | `0` | `1` runs processing inline. For development and tests only |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated origins allowed to call the API from a browser |
| `OCR_TIMEOUT_SECONDS` | `60` | Time limit for one Tesseract call |
| `OCR_MAX_PAGES` | `20` | Pages of one PDF that are OCR'd when they have no text layer |
| `LLM_BASE_URL` | empty | OpenAI-compatible base URL for the optional L2 stage |
| `LLM_API_KEY` | empty | Key for that provider. Keep it on the server only |
| `LLM_MODEL` | empty | Model name at that provider. L2 is off unless all three LLM variables are set |
| `VITE_API_URL` | `http://127.0.0.1:8000` | Frontend: where the API is |
| `PYTHON` | `python3` | Frontend tests: the Python used to start the backend in the live integration test |

## Settings added in the review and security pass

| Variable | Default | Purpose |
|---|---|---|
| `RATE_LIMIT_BACKEND` | `memory` (`redis` in production) | Where failed sign-in counts are kept. `redis` shares them across API processes |
| `LOG_FORMAT` | `text` (`json` in production) | One JSON object per line, or readable text |
| `LOG_LEVEL` | `INFO` | Logging threshold |
| `MALWARE_SCAN` | `off` (`required` in production) | `required` sends every upload to clamd and refuses it when clamd is unreachable |
| `CLAMAV_HOST`, `CLAMAV_PORT`, `CLAMAV_TIMEOUT` | `127.0.0.1`, `3310`, `30` | Where the clamd daemon listens, and how long to wait for its answer |
