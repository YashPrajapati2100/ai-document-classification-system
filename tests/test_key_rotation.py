"""Encryption key rotation: old files keep opening, rotation moves them to the new key, and tampering is still caught."""
import os

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.storage import MAGIC_V1, Cipher, LocalStorage, StorageError, key_id_of, rotate_all

OLD = os.urandom(32)
NEW = os.urandom(32)


def write_format_one(root, tenant, name, plaintext, key):
    """A file as the first release wrote it: one key, no key id."""
    from app.storage import HKDF, hashes
    ref = f"local:{tenant}/{name}"
    derived = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=f"tenant:{tenant}".encode()).derive(key)
    nonce = os.urandom(12)
    blob = MAGIC_V1 + nonce + AESGCM(derived).encrypt(nonce, plaintext, ref.encode())
    (root / str(tenant)).mkdir(parents=True, exist_ok=True)
    (root / str(tenant) / name).write_bytes(blob)
    return ref


def test_files_from_the_first_release_still_open(tmp_path):
    name = "a" * 64 + ".txt"
    ref = write_format_one(tmp_path, 3, name, b"old file", OLD)
    storage = LocalStorage(tmp_path, Cipher([("old", OLD)]))
    assert storage.get(3, ref) == b"old file"


def test_rotation_moves_every_file_to_the_new_key_and_the_old_key_can_be_dropped(tmp_path):
    old_storage = LocalStorage(tmp_path, Cipher([("old", OLD)]))
    refs = [old_storage.put(5, f"{i:064x}.txt", f"document {i}".encode()) for i in range(3)]
    ring = LocalStorage(tmp_path, Cipher([("new", NEW), ("old", OLD)]))
    assert rotate_all(ring) == 3
    assert rotate_all(ring) == 0  # idempotent: nothing left under the old key
    for path in (tmp_path / "5").iterdir():
        assert key_id_of(path.read_bytes()) == "new"
    only_new = LocalStorage(tmp_path, Cipher([("new", NEW)]))
    assert only_new.get(5, refs[1]) == b"document 1"


def test_a_file_under_a_removed_key_is_refused_clearly(tmp_path):
    LocalStorage(tmp_path, Cipher([("gone", OLD)])).put(9, "b" * 64 + ".txt", b"lost key")
    with pytest.raises(StorageError, match="no longer configured"):
        LocalStorage(tmp_path, Cipher([("other", NEW)])).get(9, f"local:9/{'b' * 64}.txt")


def test_tampering_is_still_detected_after_rotation(tmp_path):
    storage = LocalStorage(tmp_path, Cipher([("new", NEW)]))
    name = "c" * 64 + ".txt"
    ref = storage.put(2, name, b"integrity")
    path = tmp_path / "2" / name
    path.write_bytes(path.read_bytes()[:-1] + bytes([path.read_bytes()[-1] ^ 1]))
    with pytest.raises(StorageError, match="integrity"):
        storage.get(2, ref)


def test_s3_rotation_rewrites_objects_under_the_primary_key():
    import boto3
    from moto import mock_aws
    from app.storage import S3Storage
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket="rotation-test")
        old = S3Storage("rotation-test", "documents/", client, Cipher([("old", OLD)]))
        ref = old.put(4, "d" * 64 + ".txt", b"cloud file")
        ring = S3Storage("rotation-test", "documents/", client, Cipher([("new", NEW), ("old", OLD)]))
        assert rotate_all(ring) == 1
        body = client.get_object(Bucket="rotation-test", Key="documents/4/" + "d" * 64 + ".txt")["Body"].read()
        assert key_id_of(body) == "new"
        assert S3Storage("rotation-test", "documents/", client, Cipher([("new", NEW)])).get(4, ref) == b"cloud file"
