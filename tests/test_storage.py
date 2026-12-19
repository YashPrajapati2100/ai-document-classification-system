import os
import subprocess
import sys
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from app.storage import Cipher, LocalStorage, S3Storage, StorageError

KEY = bytes(range(32))
NAME = "a" * 64 + ".txt"
ROOT = Path(__file__).resolve().parent.parent


def test_local_files_are_encrypted_at_rest(tmp_path):
    st = LocalStorage(tmp_path, Cipher(KEY))
    ref = st.put(7, NAME, b"secret invoice text")
    assert st.get(7, ref) == b"secret invoice text"
    raw = (tmp_path / "7" / NAME).read_bytes()
    assert raw.startswith(b"DCC2") and b"secret invoice" not in raw


def test_tampered_files_fail_their_integrity_check(tmp_path):
    st = LocalStorage(tmp_path, Cipher(KEY))
    ref = st.put(7, NAME, b"payload")
    path = tmp_path / "7" / NAME
    blob = bytearray(path.read_bytes())
    blob[-1] ^= 1
    path.write_bytes(bytes(blob))
    with pytest.raises(StorageError, match="integrity"):
        st.get(7, ref)


def test_other_tenants_and_path_tricks_are_refused(tmp_path):
    st = LocalStorage(tmp_path, Cipher(KEY))
    ref = st.put(7, NAME, b"payload")
    with pytest.raises(StorageError):
        st.get(8, ref)
    with pytest.raises(StorageError):
        st.get(7, "local:7/../../etc/passwd")
    with pytest.raises(StorageError):
        st.put(7, "../escape.txt", b"x")


def test_s3_objects_are_encrypted_and_tenant_scoped():
    with mock_aws():  # an in-process S3 mock; real AWS or MinIO has not been tested
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket="docs-test")
        st = S3Storage("docs-test", "documents/", client, Cipher(KEY))
        ref = st.put(7, NAME, b"s3 payload")
        assert st.get(7, ref) == b"s3 payload"
        stored = client.get_object(Bucket="docs-test", Key=f"documents/7/{NAME}")["Body"].read()
        assert b"s3 payload" not in stored
        with pytest.raises(StorageError):
            st.get(8, ref)


def test_production_refuses_to_start_without_a_file_key():
    env = {k: v for k, v in os.environ.items() if k != "FILE_ENCRYPTION_KEY"}
    env.update({"ENVIRONMENT": "production", "JWT_SECRET": "x" * 40, "PYTHONPATH": str(ROOT)})
    r = subprocess.run([sys.executable, "-c", "import app.config"], env=env, cwd=ROOT, capture_output=True, text=True)
    assert r.returncode != 0 and "FILE_ENCRYPTION_KEY" in r.stderr
