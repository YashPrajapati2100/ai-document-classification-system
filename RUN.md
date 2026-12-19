# Run the app (open mode, no sign-in)

Ubuntu 24.04. Run each block from the project folder.

## 1. System packages
    sudo apt update
    sudo apt install -y python3-venv python3-pip build-essential curl unzip postgresql postgresql-client redis-server tesseract-ocr tesseract-ocr-eng libgl1 libglib2.0-0
    sudo systemctl enable --now postgresql redis-server

## 2. Node 22
    curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
    sudo apt install -y nodejs
    node -v    # v22.x

## 3. Database
    sudo -u postgres psql -c "CREATE USER documents WITH PASSWORD 'change-me-now';"
    sudo -u postgres psql -c "CREATE DATABASE documents OWNER documents;"

## 4. Python environment and Node packages
    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    cd frontend && npm ci && cd ..

## 5. Settings
    cp .env.example .env
    export DATABASE_URL="postgresql+psycopg://documents:change-me-now@127.0.0.1:5432/documents"
    export JWT_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
    export AUTH_MODE=open ENVIRONMENT=development CELERY_EAGER=0

## 6. Create the tables
    .venv/bin/alembic upgrade head

## 7. Start (one terminal each; repeat step 5's exports in each)
    .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
    .venv/bin/celery -A app.workers.celery_app worker -Q interactive,bulk --concurrency 2
    cd frontend && npm run dev          # open http://localhost:5173

No sign-in is needed. Open http://localhost:5173 and upload a document.

Production refuses AUTH_MODE=open. Use AUTH_MODE=accounts there, and set real secrets (see docs/deployment.md).
