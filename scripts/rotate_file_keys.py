"""Re-encrypt stored originals under the primary key of FILE_ENCRYPTION_KEYS.

1. Set FILE_ENCRYPTION_KEYS='new:<base64>,old:<base64>' (keep the old key listed).
2. Run: python scripts/rotate_file_keys.py
3. Check that documents still download, then remove the old key from FILE_ENCRYPTION_KEYS.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402
from app.storage import Cipher, LocalStorage, S3Storage, load_keyring, rotate_all  # noqa: E402


def main():
    if not config.FILE_ENCRYPTION_KEYS:
        raise SystemExit("Set FILE_ENCRYPTION_KEYS first, with the new key first and the old key still listed.")
    cipher = Cipher(load_keyring())
    if config.STORAGE_BACKEND == "s3":
        import boto3
        client = boto3.client("s3", endpoint_url=config.S3_ENDPOINT_URL or None, region_name=config.S3_REGION or None)
        storage = S3Storage(config.S3_BUCKET, config.S3_PREFIX, client, cipher)
    else:
        storage = LocalStorage(config.STORAGE_DIR, cipher)
    print(f"Re-encrypted {rotate_all(storage)} files under key '{cipher.primary}'.")


if __name__ == "__main__":
    main()
