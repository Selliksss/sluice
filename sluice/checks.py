"""Deterministic input checks, run before the model sees the item.

Two things that are cheap to verify and expensive to miss:

  encoding   a file that declares one charset and is written in another
  arithmetic a total that does not equal the parts it claims to sum

Neither needs a model. Both are the quiet failures that let a confident wrong
number through, so they are checked in code and handed to the agent as facts.
"""
from __future__ import annotations

import re

DECLARED = re.compile(r"charset\s*=\s*([A-Za-z0-9_-]+)", re.I)
# a label, some filler, then a currency amount at the end of the line
LINE = re.compile(
    r"^\s*(?P<label>[A-Za-z][A-Za-z0-9 %/()'-]*?)\s*[.\u2026\s]*(?:[£$€])?\s*"
    r"(?P<amount>\d{1,3}(?:,\d{3})*(?:\.\d{2})?)\s*$"
)
CURRENCY = {"£": "GBP", "$": "USD", "€": "EUR"}


def declared_charset(text: str) -> str | None:
    m = DECLARED.search(text[:400])
    return m.group(1).lower() if m else None


def check_encoding(raw: bytes, text: str) -> dict | None:
    """Does the file decode cleanly as the charset it declares?"""
    dec = declared_charset(text)
    if not dec:
        return None
    try:
        raw.decode(dec)
        return None
    except (UnicodeDecodeError, LookupError):
        pass
    for alt in ("cp1252", "latin-1"):
        try:
            raw.decode(alt)
            return {
                "issue": "encoding mismatch",
                "declared": dec,
                "actually_decodes_as": alt,
                "detail": f"file declares {dec} but the bytes are not valid {dec}",
            }
        except UnicodeDecodeError:
            continue
    return {"issue": "encoding mismatch", "declared": dec, "detail": f"not valid {dec}"}


def amounts(text: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for line in text.splitlines():
        m = LINE.match(line)
        if not m:
            continue
        label = " ".join(m.group("label").lower().split())
        val = float(m.group("amount").replace(",", ""))
        out.setdefault(label, val)
    return out


def check_arithmetic(text: str) -> list[dict]:
    """subtotal + VAT should equal the total. Report when it does not."""
    found = amounts(text)
    sub = _pick(found, ("subtotal",))
    vat = _pick(found, ("vat", "vat at 0%", "tax"))
    total = _pick(found, ("total", "total due", "amount due"))
    if sub is None or total is None:
        return []
    v = vat or 0.0
    if abs((sub + v) - total) > 0.005:
        return [{
            "issue": "arithmetic mismatch",
            "subtotal": sub,
            "vat": v,
            "stated_total": total,
            "expected_total": round(sub + v, 2),
            "detail": f"total {total:.2f} does not equal subtotal {sub:.2f} plus VAT {v:.2f}",
        }]
    return []


def _pick(found: dict[str, float], keys: tuple[str, ...]) -> float | None:
    for k in keys:
        for label, val in found.items():
            if label == k or label.startswith(k):
                return val
    return None


def run_checks(path) -> list[dict]:
    raw = open(path, "rb").read()
    text = raw.decode("utf-8", "replace")
    issues = []
    enc = check_encoding(raw, text)
    if enc:
        issues.append(enc)
    # re-read with the best charset so the number checks see real symbols
    for codec in ("utf-8", "cp1252", "latin-1"):
        try:
            text = raw.decode(codec)
            break
        except UnicodeDecodeError:
            continue
    issues.extend(check_arithmetic(text))
    return issues
