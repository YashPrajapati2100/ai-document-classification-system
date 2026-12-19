import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.workers.celery_app import celery_app

ROOT = Path(__file__).resolve().parent.parent
LOG = "/tmp/dcc-celery-worker.log"
client = TestClient(app)
pytestmark = pytest.mark.skipif(os.environ.get("TEST_REDIS") != "1", reason="redis-server is not installed")


@pytest.fixture(scope="module")
def worker():
    env = {**os.environ, "CELERY_EAGER": "0", "PYTHONPATH": str(ROOT)}
    with open(LOG, "w") as log:
        proc = subprocess.Popen([sys.executable, "-m", "celery", "-A", "app.workers.celery_app", "worker",
                                 "--pool=solo", "-Q", "interactive,bulk", "--loglevel=INFO"],
                                cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        time.sleep(8)  # worker start-up; a queued message waits in Redis either way
        yield proc
        proc.terminate()
        proc.wait(timeout=30)


def test_upload_is_processed_by_a_real_celery_worker(worker):
    r = client.post("/api/v1/auth/register", json={"org_name": "Queue Co", "email": "queue-admin@queue.test", "password": "correct-horse-1"})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    celery_app.conf.task_always_eager = False  # publish to Redis instead of running inline
    try:
        doc = client.post("/api/v1/documents", headers=headers, files={"file": ("invoice.txt", b"Invoice 8001 amount due 90 usd subtotal vat", "text/plain")}).json()
        current, deadline = doc, time.time() + 60
        while time.time() < deadline and current["status"] in ("queued", "processing"):
            time.sleep(0.5)
            current = client.get(f"/api/v1/documents/{doc['id']}", headers=headers).json()
        assert current["status"] == "auto" and current["label"] == "Invoice", open(LOG).read()[-2000:]
    finally:
        celery_app.conf.task_always_eager = True
