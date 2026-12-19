import atexit
import os
import shutil
import socket
import subprocess
import tempfile
import time

_tmp = tempfile.mkdtemp(prefix="dcc-test-")
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL") or f"sqlite:///{_tmp}/test.db"
os.environ["STORAGE_DIR"] = f"{_tmp}/storage"
os.environ["JWT_SECRET"] = "test-only-secret-" + "x" * 40
os.environ["AUTH_MODE"] = "accounts"  # the authentication tests exercise sign-in; open mode is tested separately
os.environ["CELERY_EAGER"] = "1"  # unit tests run tasks inline; test_worker.py uses a real Redis worker
os.environ.pop("LLM_API_KEY", None)

# Start a private Redis server before the app is imported, so Celery's broker URL is correct from the start.
if shutil.which("redis-server"):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        _port = s.getsockname()[1]
    _redis = subprocess.Popen(["redis-server", "--port", str(_port), "--save", "", "--appendonly", "no"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    atexit.register(_redis.terminate)
    os.environ["REDIS_URL"] = f"redis://127.0.0.1:{_port}/0"
    os.environ["TEST_REDIS"] = "1"
    import redis as redis_lib  # noqa: E402
    for _ in range(100):
        try:
            redis_lib.Redis(port=_port).ping()
            break
        except redis_lib.ConnectionError:
            time.sleep(0.05)

from sqlalchemy import text  # noqa: E402
from app.models import engine, init_db  # noqa: E402

if engine.dialect.name == "postgresql":
    # The suite starts from an empty schema, so it must never run against a database that holds real data.
    if "test" not in (engine.url.database or ""):
        raise RuntimeError("TEST_DATABASE_URL must name a database whose name contains 'test'")
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
    with engine.begin() as conn:
        conn.execute(text("CREATE SCHEMA public"))

init_db()  # applies the Alembic migrations
