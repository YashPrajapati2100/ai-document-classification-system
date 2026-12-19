"""Back up the database and the local encrypted storage, with a SHA-256 manifest.

  python scripts/backup.py create --out backups/
  python scripts/backup.py verify backups/<timestamp>/

The storage archive leaves out the development key file (.file_key). A backup must never carry its own decryption key:
keep FILE_ENCRYPTION_KEY in a secrets manager and restore with the same value.
"""
import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tarfile
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import config  # noqa: E402


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def backup_database(url, dest_dir):
    if url.startswith("sqlite:///"):
        dest = dest_dir / "database.sqlite3"
        source, target = sqlite3.connect(url[len("sqlite:///"):]), sqlite3.connect(dest)
        try:
            source.backup(target)  # consistent copy even while the database is in use
        finally:
            target.close()
            source.close()
        return dest
    if url.startswith("postgresql"):
        parts = urllib.parse.urlsplit(url.replace("+psycopg2", "").replace("+psycopg", ""))
        env = dict(os.environ)
        if parts.password:
            env["PGPASSWORD"] = urllib.parse.unquote(parts.password)  # not on the command line, so not in process lists
        dest = dest_dir / "database.dump"
        subprocess.run(["pg_dump", "--format=custom", "--no-owner", "--file", str(dest),
                        "--host", parts.hostname or "localhost", "--port", str(parts.port or 5432),
                        "--username", urllib.parse.unquote(parts.username or ""), parts.path.lstrip("/")],
                       check=True, env=env, capture_output=True, text=True)
        return dest
    raise SystemExit("DATABASE_URL must be sqlite or postgresql")


def backup_storage(storage_dir, dest_dir):
    dest = dest_dir / "storage.tar.gz"
    with tarfile.open(dest, "w:gz") as tar:
        if Path(storage_dir).is_dir():
            tar.add(storage_dir, arcname="storage",
                    filter=lambda info: None if info.name.endswith(".file_key") else info)
    return dest


def create(database_url, storage_dir, out):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest_dir = Path(out) / stamp
    dest_dir.mkdir(parents=True, exist_ok=False)
    files = [backup_database(database_url, dest_dir), backup_storage(storage_dir, dest_dir)]
    manifest = {
        "created_at": stamp,
        "files": {f.name: {"sha256": sha256(f), "bytes": f.stat().st_size} for f in files},
        "restore_note": "Restoring the storage archive also needs FILE_ENCRYPTION_KEY, which is not included.",
    }
    (dest_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return dest_dir


def verify(backup_dir):
    """Return a list of problems. An empty list means every file matches its recorded checksum."""
    backup_dir = Path(backup_dir)
    manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    for name, meta in manifest["files"].items():
        path = backup_dir / name
        if not path.exists():
            problems.append(f"missing: {name}")
        elif sha256(path) != meta["sha256"]:
            problems.append(f"checksum mismatch: {name}")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("create")
    c.add_argument("--out", required=True)
    c.add_argument("--database-url", default=config.DATABASE_URL)
    c.add_argument("--storage-dir", default=str(config.STORAGE_DIR))
    v = sub.add_parser("verify")
    v.add_argument("backup_dir")
    args = parser.parse_args()
    if args.command == "create":
        folder = create(args.database_url, args.storage_dir, args.out)
        print(f"Backup written to {folder}")
    else:
        problems = verify(args.backup_dir)
        if problems:
            print("\n".join(problems))
            raise SystemExit(1)
        print("Backup verified: every file matches its checksum.")


if __name__ == "__main__":
    main()
