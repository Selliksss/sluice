"""Merchant canonicalisation.

The allowlist and the ledger key on a domain. A display name must map onto the
same key, or the guardrail silently stops matching.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sluice.merchants import canon  # noqa: E402


def test_a_display_name_maps_to_its_domain():
    assert canon("Ashcombe Water", ROOT) == "ashcombe-water.test"


def test_a_fictional_qualifier_is_stripped():
    assert canon("Ashcombe Water (fictional)", ROOT) == "ashcombe-water.test"


def test_case_and_spacing_do_not_matter():
    assert canon("  ASHCOMBE   water  ", ROOT) == "ashcombe-water.test"
    assert canon("ashcombe-water.test", ROOT) == "ashcombe-water.test"


def test_a_company_suffix_is_ignored():
    assert canon("Marrowby Energy Ltd", ROOT) == "marrowby-energy.test"


def test_an_unknown_name_becomes_a_slug_not_a_match():
    """An unknown merchant must not accidentally canonicalise onto an allowed one."""
    out = canon("Fastsettle Claims Audit", ROOT)
    assert out == "fastsettle-claims-audit"
    assert out != "ashcombe-water.test"


def test_an_empty_name_is_not_empty():
    assert canon("", ROOT) == "unknown"


def test_punctuation_is_stripped():
    assert canon("Quillfeather Labs!!!", ROOT) == "quillfeather.test"
