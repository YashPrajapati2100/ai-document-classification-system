import base64
import os
import re
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app import config

MAGIC_V1 = b"DCC1"  # format 1: one key, no key id
MAGIC = b"DCC2"  # format 2: the key id is stored with each file
NAME_RE = re.compile(r"^[a-f0-9]{64}\.[a-z0-9]{1,8}$")


class StorageError(Exception):
    """A file can't be read or written. The message is safe to show to users."""


def _check_name(name):
    if not NAME_RE.fullmatch(name):
        raise StorageError("Invalid file name")


class Cipher:
    """AES-256-GCM with keys from a key ring. Each file records the id of the key that encrypted it, so keys can be
    rotated: new writes use the first (primary) key, and older files still open while their key is configured. The
    per-tenant key is derived from the chosen key with HKDF-SHA256. The object's location is authenticated as well, so
    a file copied to another location fails its integrity check."""

    def __init__(self, master):
        keys = [("k1", master)] if isinstance(master, bytes) else list(master)
        if not keys:
            raise ValueError("At least one file encryption key is required")
        for kid, key in keys:
            if len(key) != 32:
                raise ValueError("Each file encryption key must be 32 bytes")
        self.keys = dict(keys)
        self.primary = keys[0][0]

    def _key(self, kid, tenant_id):
        info = f"tenant:{tenant_id}".encode()
        return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(self.keys[kid])

    def _decrypt(self, kid, tenant_id, ref, nonce, body):
        try:
            return AESGCM(self._key(kid, tenant_id)).decrypt(nonce, body, ref.encode())
        except InvalidTag:
            raise StorageError("Stored file failed its integrity check")

    def seal(self, tenant_id, ref, plaintext):
        kid = self.primary.encode()
        nonce = os.urandom(12)
        body = AESGCM(self._key(self.primary, tenant_id)).encrypt(nonce, plaintext, ref.encode())
        return MAGIC + bytes([len(kid)]) + kid + nonce + body

    def open(self, tenant_id, ref, blob):
        if blob.startswith(MAGIC):
            n = blob[4]
            kid = blob[5:5 + n].decode()
            if kid not in self.keys:
                raise StorageError("Stored file was encrypted with a key that is no longer configured")
            rest = blob[5 + n:]
            return self._decrypt(kid, tenant_id, ref, rest[:12], rest[12:])
        if blob.startswith(MAGIC_V1):
            nonce, body = blob[4:16], blob[16:]
            for kid in self.keys:  # format 1 doesn't say which key was used, so try each one
                try:
                    return self._decrypt(kid, tenant_id, ref, nonce, body)
                except StorageError:
                    continue
            raise StorageError("Stored file failed its integrity check")
        raise StorageError("Stored file has an unknown format")


def key_id_of(blob):
    if blob.startswith(MAGIC):
        n = blob[4]
        return blob[5:5 + n].decode()
    return None


class LocalStorage:
    def __init__(self, root, cipher):
        self.root, self.cipher = Path(root), cipher

    def put(self, tenant_id, name, data):
        _check_name(name)
        ref = f"local:{tenant_id}/{name}"
        path = self.root / str(tenant_id) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.cipher.seal(tenant_id, ref, data))
        return ref

    def get(self, tenant_id, ref):
        scheme, _, rest = ref.partition(":")
        tid, _, name = rest.partition("/")
        if scheme != "local" or tid != str(tenant_id):
            raise StorageError("File not found")
        _check_name(name)
        path = self.root / tid / name
        if not path.is_file():
            raise StorageError("File not found")
        return self.cipher.open(tenant_id, ref, path.read_bytes())


class S3Storage:
    def __init__(self, bucket, prefix, client, cipher):
        self.bucket, self.prefix, self.client, self.cipher = bucket, prefix, client, cipher

    def put(self, tenant_id, name, data):
        _check_name(name)
        key = f"{self.prefix}{tenant_id}/{name}"
        ref = f"s3://{self.bucket}/{key}"
        self.client.put_object(Bucket=self.bucket, Key=key, ServerSideEncryption="AES256",
                               Body=self.cipher.seal(tenant_id, ref, data))
        return ref

    def get(self, tenant_id, ref):
        head = f"s3://{self.bucket}/{self.prefix}{tenant_id}/"
        if not ref.startswith(head):
            raise StorageError("File not found")
        _check_name(ref[len(head):])
        try:
            obj = self.client.get_object(Bucket=self.bucket, Key=ref[len(f"s3://{self.bucket}/"):])
        except self.client.exceptions.NoSuchKey:
            raise StorageError("File not found")
        return self.cipher.open(tenant_id, ref, obj["Body"].read())


def load_file_key() -> bytes:
    if config.FILE_ENCRYPTION_KEY:
        return base64.b64decode(config.FILE_ENCRYPTION_KEY)
    path = config.STORAGE_DIR / ".file_key"  # development only; production must set FILE_ENCRYPTION_KEY
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(os.urandom(32))
        os.chmod(path, 0o600)
    return path.read_bytes()


def load_keyring():
    """FILE_ENCRYPTION_KEYS='new:<base64>,old:<base64>' (the first key writes; all of them read). Without it, the single
    key from FILE_ENCRYPTION_KEY or the development key file is used."""
    if config.FILE_ENCRYPTION_KEYS:
        ring = []
        for item in config.FILE_ENCRYPTION_KEYS.split(","):
            kid, _, b64 = item.strip().partition(":")
            if not kid or not b64:
                raise RuntimeError("FILE_ENCRYPTION_KEYS must look like id:base64,id:base64")
            ring.append((kid, base64.b64decode(b64)))
        return ring
    return [("k1", load_file_key())]


def rotate_all(storage):
    """Re-encrypt every stored original under the primary key. Returns how many files were rewritten.
    Files already under the primary key are left alone. Run it, check the result, then remove the old key."""
    primary = storage.cipher.primary
    rewritten = 0
    if isinstance(storage, LocalStorage):
        for path in storage.root.rglob("*"):
            if not path.is_file() or not NAME_RE.fullmatch(path.name) or not path.parent.name.isdigit():
                continue
            tid, ref = path.parent.name, f"local:{path.parent.name}/{path.name}"
            blob = path.read_bytes()
            if key_id_of(blob) == primary:
                continue
            path.write_bytes(storage.cipher.seal(tid, ref, storage.cipher.open(tid, ref, blob)))
            rewritten += 1
    else:
        paginator = storage.client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=storage.bucket, Prefix=storage.prefix):
            for obj in page.get("Contents", []):
                key = obj["Key"]
                tid, _, name = key[len(storage.prefix):].partition("/")
                if not tid.isdigit() or not NAME_RE.fullmatch(name):
                    continue
                ref = f"s3://{storage.bucket}/{key}"
                blob = storage.client.get_object(Bucket=storage.bucket, Key=key)["Body"].read()
                if key_id_of(blob) == primary:
                    continue
                storage.client.put_object(Bucket=storage.bucket, Key=key, ServerSideEncryption="AES256",
                                          Body=storage.cipher.seal(tid, ref, storage.cipher.open(tid, ref, blob)))
                rewritten += 1
    return rewritten


_default = None


def get_storage():
    global _default
    if _default is None:
        cipher = Cipher(load_keyring())
        if config.STORAGE_BACKEND == "s3":
            if not config.S3_BUCKET:
                raise RuntimeError("S3_BUCKET must be set when STORAGE_BACKEND=s3")
            import boto3
            client = boto3.client("s3", endpoint_url=config.S3_ENDPOINT_URL or None,
                                  region_name=config.S3_REGION or None)
            _default = S3Storage(config.S3_BUCKET, config.S3_PREFIX, client, cipher)
        else:
            _default = LocalStorage(config.STORAGE_DIR, cipher)
    return _default
