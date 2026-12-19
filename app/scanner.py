"""Malware scanning with ClamAV's clamd daemon over TCP, using the INSTREAM protocol.

MALWARE_SCAN=off skips scanning (development only). MALWARE_SCAN=required sends every upload to clamd before it is
stored, and refuses the upload when clamd can't be reached or answers unexpectedly. The system fails closed.
"""
import logging
import socket
import struct

from app import config

log = logging.getLogger(__name__)
CHUNK = 8192


class Infected(Exception):
    def __init__(self, signature):
        super().__init__(signature)
        self.signature = signature


class ScannerUnavailable(Exception):
    pass


def _read_reply(sock):
    buf = bytearray()
    while True:
        chunk = sock.recv(512)
        if not chunk:
            break
        buf += chunk
        if b"\0" in chunk:
            break
    return bytes(buf).split(b"\0", 1)[0].decode("utf-8", "replace").strip()


def scan_bytes(data: bytes) -> None:
    """Raise Infected if clamd reports a signature, ScannerUnavailable if no verdict can be obtained."""
    if config.MALWARE_SCAN == "off":
        return
    try:
        with socket.create_connection((config.CLAMAV_HOST, config.CLAMAV_PORT), timeout=config.CLAMAV_TIMEOUT) as sock:
            sock.sendall(b"zINSTREAM\0")
            for i in range(0, len(data), CHUNK):
                part = data[i:i + CHUNK]
                sock.sendall(struct.pack("!I", len(part)) + part)
            sock.sendall(struct.pack("!I", 0))  # a zero-length chunk ends the stream
            reply = _read_reply(sock)
    except OSError as e:
        log.error("Malware scanner unreachable at %s:%s (%s)", config.CLAMAV_HOST, config.CLAMAV_PORT, type(e).__name__)
        raise ScannerUnavailable("the malware scanner is unreachable") from e
    verdict = reply.split(": ", 1)[1] if ": " in reply else ""  # replies look like "stream: OK"
    if verdict == "OK":
        return
    if verdict.endswith(" FOUND"):
        signature = verdict[:-len(" FOUND")]
        log.warning("Upload rejected by malware scan (%s)", signature)
        raise Infected(signature)
    log.error("Unexpected malware scanner reply: %r", reply[:200])
    raise ScannerUnavailable("the malware scanner gave an unexpected reply")
