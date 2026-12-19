"""Detect and mask personal data in text the API returns, with deterministic patterns.

Covered: e-mail addresses, phone numbers (with a + or separators), payment card numbers (Luhn-checked), IBANs
(mod-97-checked) and US social security numbers. This is pattern matching, not complete PII detection: names,
postal addresses and free-text identifiers are not found. Masking applies to what the API and the screens show.
Classification runs on the original text inside the server.
"""
import re

from app import config

EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}\b")
CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
PHONE = re.compile(r"(?<![\w.])\+?\d[\d ().-]{6,}\d(?!\w|\.\w)(?![ ().-]\d)")


def _luhn(digits):
    total, parity = 0, len(digits) % 2
    for i, ch in enumerate(digits):
        d = int(ch)
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _iban_ok(candidate):
    s = candidate.replace(" ", "")
    if not 15 <= len(s) <= 34:
        return False
    rearranged = s[4:] + s[:4]
    number = "".join(str(int(c, 36)) for c in rearranged)
    return int(number) % 97 == 1


def _card_ok(candidate):
    digits = re.sub(r"\D", "", candidate)
    return 13 <= len(digits) <= 19 and _luhn(digits)


def _phone_ok(candidate):
    digits = re.sub(r"\D", "", candidate)
    groups = [g for g in re.split(r"[ ().-]+", candidate.strip("+ ")) if g]
    if len(groups) > 4 or not re.search(r"[ ().-]", candidate.strip()):  # phone-shaped only
        return False
    if candidate.startswith("+"):
        return 9 <= len(digits) <= 15
    return 9 <= len(digits) <= 13  # longer digit runs are card or account numbers, not phone numbers


def _apply(text, pattern, label, accept, counts):
    def repl(m):
        if accept(m.group(0)):
            counts[label] = counts.get(label, 0) + 1
            return f"[{label}]"
        return m.group(0)
    return pattern.sub(repl, text)


def mask(text):
    """Return (masked_text, counts_by_kind). Nothing changes when masking is off."""
    counts = {}
    if not text or not config.PII_MASKING:
        return text or "", counts
    text = _apply(text, IBAN, "IBAN", _iban_ok, counts)
    text = _apply(text, CARD, "CARD", _card_ok, counts)
    text = _apply(text, SSN, "SSN", lambda _: True, counts)
    text = _apply(text, EMAIL, "EMAIL", lambda _: True, counts)
    text = _apply(text, PHONE, "PHONE", _phone_ok, counts)
    return text, counts


def shown(text):
    """The text as the API and the screens may show it."""
    return mask(text)[0]
