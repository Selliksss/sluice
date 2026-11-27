"""Merchant names, canonicalised.

An agent will happily call a merchant "Ashcombe Water", "ashcombe water" or
"Ashcombe Water (fictional)" on three different days. The allowlist and the
ledger key on a domain, so every name is mapped to one before it is compared.
An unknown name is slugged rather than trusted, which keeps it out of the
allowlist instead of quietly matching something.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

_cache: dict[str, dict[str, str]] = {}


def _load(root: Path) -> dict[str, str]:
    key = str(root)
    if key in _cache:
        return _cache[key]
    path = root / "data" / "merchants.json"
    table: dict[str, str] = {}
    if path.exists():
        for canonical, aliases in json.loads(path.read_text()).items():
            table[canonical] = canonical
            for a in aliases:
                table[_norm(a)] = canonical
    _cache[key] = table
    return table


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 .-]", " ", str(s).lower()).split())


def canon(name: str, root: Path) -> str:
    table = _load(root)
    n = _norm(name)
    if n in table:
        return table[n]
    # drop a leading article or a trailing qualifier
    trimmed = re.sub(r"\b(ltd|limited|inc|plc|llc)\b", "", n).strip()
    if trimmed in table:
        return table[trimmed]
    return n.replace(" ", "-") or "unknown"
