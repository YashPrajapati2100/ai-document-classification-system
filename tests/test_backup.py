"""Backups: the CLI writes a checksum manifest, verification detects tampering, and the archive never holds the key."""
import json
import os
import sqlite3
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(*args):
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "backup.py"), *args],
                          capture_output=True, text=True, timeout=300)


def test_sqlite_backup_is_consistent_verified_and_leaves_out_the_key(tmp_path):
    db = tmp_path / "live.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE documents (id INTEGER PRIMARY KEY, filename TEXT)")
    con.executemany("INSERT INTO documents (filename) VALUES (?)", [("a.pdf",), ("b.pdf",)])
    con.commit()
    con.close()
    storage = tmp_path / "storage"
    (storage / "1").mkdir(parents=True)
    (storage / "1" / "encrypted.bin").write_bytes(b"ciphertext")
    (storage / ".file_key").write_text("must not be backed up")
    out = tmp_path / "backups"

    created = run("create", "--out", str(out), "--database-url", f"sqlite:///{db}", "--storage-dir", str(storage))
    assert created.returncode == 0, created.stderr
    folder = next(out.iterdir())
    assert run("verify", str(folder)).returncode == 0

    copy = sqlite3.connect(folder / "database.sqlite3")
    assert copy.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 2
    copy.close()

    with tarfile.open(folder / "storage.tar.gz") as tar:
        names = tar.getnames()
    assert any(n.endswith("encrypted.bin") for n in names)
    assert not any(n.endswith(".file_key") for n in names)

    (folder / "database.sqlite3").write_bytes(b"tampered")
    tampered = run("verify", str(folder))
    assert tampered.returncode == 1 and "checksum mismatch: database.sqlite3" in tampered.stdout


def test_postgres_backup_uses_pg_dump_when_a_postgres_database_is_configured(tmp_path):
    # Backups are taken by a role that can read every row (superuser or BYPASSRLS), not by the application role.
    url = os.getenv("TEST_BACKUP_DATABASE_URL", "")
    if not url.startswith("postgresql"):
        import pytest
        pytest.skip("set TEST_BACKUP_DATABASE_URL to a PostgreSQL URL for a backup role to test pg_dump backups")
    out = tmp_path / "pg-backups"
    created = run("create", "--out", str(out), "--database-url", url, "--storage-dir", str(tmp_path / "none"))
    assert created.returncode == 0, created.stderr
    folder = next(out.iterdir())
    assert run("verify", str(folder)).returncode == 0
    listing = subprocess.run(["pg_restore", "--list", str(folder / "database.dump")], capture_output=True, text=True)
    assert listing.returncode == 0 and "TABLE" in listing.stdout
    manifest = json.loads((folder / "manifest.json").read_text())
    assert "database.dump" in manifest["files"]
