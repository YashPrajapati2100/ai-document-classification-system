"""Measure upload-to-classification latency on this machine.

Single process, SQLite in a temporary directory, inline processing, no network, and only the L0 path (no OCR, no
L1, no LLM). This is a measurement of one machine, not a load test. Usage: python scripts/benchmark.py [N]
"""
import json
import os
import platform
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
N = int(sys.argv[1]) if len(sys.argv) > 1 else 50

scratch = tempfile.mkdtemp(prefix="dcc-bench-")  # never touches a real database
os.environ["DATABASE_URL"] = f"sqlite:///{scratch}/bench.db"
os.environ["STORAGE_DIR"] = f"{scratch}/storage"
os.environ["JWT_SECRET"] = "benchmark-only-secret-" + "x" * 40
os.environ["CELERY_EAGER"] = "1"
os.environ["LLM_BASE_URL"] = os.environ["LLM_API_KEY"] = os.environ["LLM_MODEL"] = ""
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.models import init_db  # noqa: E402


def main():
    init_db()
    client = TestClient(app)
    token = client.post("/api/v1/auth/register", json={
        "org_name": "Benchmark", "email": "bench@example.test", "password": "benchmark-pass-1"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    timings = []
    for i in range(N):
        body = f"Invoice {i} amount due {i * 7 + 3} usd subtotal vat payable to supplier.".encode()
        start = time.perf_counter()
        doc = client.post("/api/v1/documents", headers=headers, files={"file": (f"bench-{i}.txt", body, "text/plain")}).json()
        timings.append((time.perf_counter() - start) * 1000)
        assert doc["status"] == "auto", doc
    timings.sort()
    report = {
        "documents": N,
        "p50_ms": round(statistics.median(timings), 1),
        "p95_ms": round(timings[int(0.95 * (N - 1))], 1),
        "max_ms": round(timings[-1], 1),
        "machine": f"{platform.machine()}, {os.cpu_count()} logical CPUs",
        "python": platform.python_version(),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
