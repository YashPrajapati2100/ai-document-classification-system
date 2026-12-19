> Read `STATUS.md` first: it lists what is complete, what is tested, and what is still blocked.

# AI Document Classification System

A multi-tenant system that takes business documents (PDF, scanned PDF, JPG, PNG, DOCX, TXT, CSV, JSON, EML),
extracts their text, classifies them through a three-stage pipeline (rules, a trained model, an optional LLM), and
routes each result: automatic acceptance, human review, or unknown. Reviewer decisions become training data for new
model versions that an administrator approves before use.

Status: a working prototype with tests. It is not a production system yet. Read `docs/security.md` and
`docs/deployment.md` before exposing it to real documents.

## Quick start (Ubuntu 24.04)

Follow `docs/install-ubuntu.md`. In short: install the system packages, create a virtual environment, run
`alembic upgrade head`, create an administrator with `scripts/create_admin.py`, and start the API, the Celery worker
and the frontend in separate terminals.

## Documentation

| Document | Contents |
|---|---|
| `docs/install-ubuntu.md` | Step-by-step installation and first run on Ubuntu |
| `docs/configuration.md` | Every environment variable and its default |
| `docs/architecture.md` | Components, processing flow, queues, tenancy, module map |
| `docs/classification.md` | L0 rules, L1 model, L2 LLM, routing thresholds, evidence checks |
| `docs/ml.md` | Training, evaluation metrics, calibration, approval and versioning |
| `docs/database.md` | Entity relationship diagram, tables, migrations |
| `docs/api.md` | How to call the API; `docs/api-endpoints.md` and `docs/openapi.json` are generated |
| `docs/security.md` | Authentication, roles, tenant isolation, encryption, known gaps |
| `docs/deployment.md` | Local, single-server and distributed deployment; sizing for 1 million documents a day |
| `docs/benchmarks.md` | Measurements made on this project, and what was not measured |
| `docs/troubleshooting.md` | Common errors and their fixes |
| `sample_documents/README.md` | The synthetic demo documents and their labels |

## Project layout

```
app/           FastAPI application: API, services, classifiers (ml.py), OCR, storage, security, Celery workers
migrations/    Alembic migrations
frontend/      React, TypeScript, Vite, Bootstrap 5 application and its tests
scripts/       Admin creation, demo seeding, sample generation, OpenAPI export, benchmark
sample_documents/  Synthetic demo documents with manifest.json
tests/         Backend tests (pytest): API, isolation, workflow, OCR, ML, storage, migrations, seed
docs/          Documentation
```

The backend lives at the project root (`app/`) rather than in `backend/`, so imports and test discovery stay simple.

## Running the tests

```bash
pytest -q                                   # backend, SQLite
TEST_DATABASE_URL="postgresql+psycopg://..." pytest -q   # backend, PostgreSQL (a database whose name contains "test")
cd frontend && npm test && npm run build    # frontend unit and live-backend integration tests, type check, build
```

The live integration test starts the backend itself, so Python with the backend requirements must be available
(set `PYTHON` if it is not `python3`).

## Operations

Health checks, logging, malware scanning, backups, the recovery sweep and CI are described in `docs/operations.md`.

## How to run the project

### 1. Requirements

Ubuntu 24.04 (the version used for testing), Python 3.12, Node.js 22, PostgreSQL 16, Redis 7 and Tesseract OCR. Install the system packages as shown in `docs/install-ubuntu.md`.

### 2. Activate Node 22

Check the active version in a new terminal:

```bash
node -v    # should print v22.x
npm -v     # should print 10.x
```

If `node -v` shows another version or "command not found", install Node 22 with one of these:

- **nvm** (recommended for development, and it switches versions per terminal):
  ```bash
  curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | bash
  # open a new terminal, then:
  nvm install 22
  nvm use 22
  nvm alias default 22
  ```
- **NodeSource** (system-wide):
  ```bash
  curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
  sudo apt install -y nodejs
  ```

Then install the frontend's dependencies from the lockfile:

```bash
cd ai-document-classification-system/frontend
npm ci
```

### 3. Backend setup

```bash
cd ai-document-classification-system
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env          # then replace JWT_SECRET and set DATABASE_URL and FILE_ENCRYPTION_KEY
set -a && source .env && set +a
alembic upgrade head
python scripts/create_admin.py --org "Acme Ltd" --email admin@acme.example
```

Every terminal that runs the API or a worker needs `set -a && source .env && set +a`.

### 4. Start the services (one terminal each)

```bash
# API
uvicorn app.main:app --host 127.0.0.1 --port 8000
# Background worker
celery -A app.workers.celery_app worker -Q interactive,bulk --concurrency 2
# Recovery sweep (re-dispatches queued jobs)
celery -A app.workers.celery_app beat
# Frontend, from frontend/
npm run dev        # open http://localhost:5173
```

Check the API with `curl http://127.0.0.1:8000/health/ready`.

### 5. Run the tests

```bash
python3 -m pytest -q                                   # backend on SQLite
TEST_DATABASE_URL="postgresql+psycopg://dcc:<password>@127.0.0.1:5432/documents_test" python3 -m pytest -q
cd frontend && npm test && npm run build
```

The live integration test starts its own backend, so `python3` must have the requirements installed (or set `PYTHON`).
