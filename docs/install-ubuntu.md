# Installing on Ubuntu 24.04

These steps assume Ubuntu 24.04 LTS, which ships Python 3.12. Use one terminal for each long-running service.
Commands are shown exactly as you should type them. Replace the placeholder passwords before you use the system.

## 1. System packages

```bash
python3 --version                       # expect Python 3.12.x
sudo apt update
sudo apt install -y python3-venv python3-pip build-essential unzip curl \
  postgresql redis-server tesseract-ocr tesseract-ocr-eng libgl1 libglib2.0-0
```

Node.js 22 (the version this project was tested with):

```bash
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt install -y nodejs
node --version                          # expect v22.x
```

Start PostgreSQL and Redis, and make them start at boot:

```bash
sudo systemctl enable --now postgresql redis-server
```

## 2. Databases

```bash
sudo -u postgres psql -c "CREATE USER documents WITH PASSWORD 'change-me-now';"
sudo -u postgres psql -c "CREATE DATABASE documents OWNER documents;"
sudo -u postgres psql -c "CREATE DATABASE documents_test OWNER documents;"
```

`documents_test` is used only by the test suite, which drops and recreates its schema. Keep the two databases separate.

## 3. Python environment

```bash
unzip ai-document-classification-system-v3.zip
cd ai-document-classification-system
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
```

## 4. Configuration

```bash
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(48))"               # use for JWT_SECRET
python3 -c "import base64, os; print(base64.b64encode(os.urandom(32)).decode())"   # use for FILE_ENCRYPTION_KEY
nano .env                               # paste the values; set both database passwords
set -a; source .env; set +a             # load the variables into this shell
```

Every terminal that runs the API or a worker needs these variables. Run the `set -a` line in each one.

## 5. Database schema

```bash
alembic upgrade head
```

## 6. First administrator

```bash
python scripts/create_admin.py --org "Acme Ltd" --email admin@acme.example
```

The script asks for a password of at least ten characters. To script it, pipe the password in with
`--password-stdin`.

## 7. Checks and demo data (optional)

```bash
pytest -q                               # expect 78 passed and 1 skipped on SQLite (79 passed on PostgreSQL)
python scripts/seed_demo.py > demo-credentials.json
```

`demo-credentials.json` contains generated passwords for the demo accounts. Keep it private, or delete it after you
note them down. The seed script refuses to run twice in the same database.

Frontend checks:

```bash
cd frontend
npm install
npm test                                # 20 tests, one of which starts the backend
npm run build
cd ..
```

## 8. Run the system (four terminals)

Terminal 1, services (already started in step 1; check them):

```bash
sudo systemctl status postgresql redis-server --no-pager
```

Terminal 2, API:

```bash
cd ai-document-classification-system
source .venv/bin/activate && set -a && source .env && set +a
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Terminal 3, background worker:

```bash
cd ai-document-classification-system
source .venv/bin/activate && set -a && source .env && set +a
celery -A app.workers.celery_app worker -Q interactive,bulk --concurrency 2 --loglevel=info
```

Terminal 4, recovery sweep. It re-dispatches any upload that was saved but never reached Redis, and it reclaims jobs whose worker died:

```bash
cd ai-document-classification-system
source .venv/bin/activate && set -a && source .env && set +a
celery -A app.workers.celery_app beat --loglevel=info
```

Terminal 5, frontend:

```bash
cd ai-document-classification-system/frontend
npm run dev
```

Open http://localhost:5173 and sign in with the administrator account. API documentation is at
http://127.0.0.1:8000/docs.

For a quick run without Redis or a worker, set `CELERY_EAGER=1` in `.env`. Uploads are then processed inside the
request. Do not use that setting in production.

If something fails, see `docs/troubleshooting.md`.
