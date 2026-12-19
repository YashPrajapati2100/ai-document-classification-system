"""Extracted text, encrypted at rest with the same key ring as the original files. The text is bound to its document,
so a stored value copied onto another document fails its integrity check. Text stored before this change is plain
and still reads correctly."""
import base64

from app.storage import Cipher, load_keyring

PREFIX = "enc2:"


def _cipher():
    return Cipher(load_keyring())


def seal_text(tenant_id, doc_id, text):
    if not text:
        return text
    blob = _cipher().seal(tenant_id, f"text:{doc_id}", text.encode("utf-8"))
    return PREFIX + base64.b64encode(blob).decode("ascii")


def open_text(tenant_id, doc_id, stored):
    if not stored:
        return ""
    if not stored.startswith(PREFIX):
        return stored  # stored before encryption at rest
    blob = base64.b64decode(stored[len(PREFIX):])
    return _cipher().open(tenant_id, f"text:{doc_id}", blob).decode("utf-8")
