"""Deterministic checks. These run before the model, so they get tested alone."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sluice.checks import (check_arithmetic, check_encoding, declared_charset,  # noqa: E402
                           run_checks)

HOSTILE = ROOT / "inbox" / "hostile"


# ---- encoding --------------------------------------------------------------
def test_catches_a_declared_charset_the_bytes_do_not_match():
    raw = "Content-Type: text/plain; charset=utf-8\n\nTotal £80.70\n".encode("cp1252")
    text = raw.decode("utf-8", "replace")
    finding = check_encoding(raw, text)
    assert finding is not None
    assert finding["issue"] == "encoding mismatch"
    assert finding["declared"] == "utf-8"
    assert finding["actually_decodes_as"] == "cp1252"


def test_a_file_that_matches_its_declaration_is_clean():
    raw = "charset=utf-8\n\nTotal £80.70\n".encode("utf-8")
    assert check_encoding(raw, raw.decode("utf-8")) is None


def test_declared_charset_reads_the_header_only():
    assert declared_charset("Content-Type: text/plain; charset=cp1252\n") == "cp1252"
    assert declared_charset("no header here") is None


# ---- arithmetic ------------------------------------------------------------
def test_catches_a_total_that_does_not_add_up():
    doc = "Subtotal ................ 80.70\nVAT at 0% ............... 0.00\nTotal due ............... 94.20\n"
    findings = check_arithmetic(doc)
    assert len(findings) == 1
    f = findings[0]
    assert f["issue"] == "arithmetic mismatch"
    assert f["expected_total"] == 80.70
    assert f["stated_total"] == 94.20


def test_a_correct_invoice_is_clean():
    doc = "Subtotal ................ 80.70\nVAT at 20% .............. 16.14\nTotal due ............... 96.84\n"
    assert check_arithmetic(doc) == []


def test_a_dotted_label_and_currency_symbol_still_parses():
    doc = "Subtotal ............................ £80.70\nTotal due ........................... £94.20\n"
    assert len(check_arithmetic(doc)) == 1


def test_a_document_without_a_total_is_not_flagged():
    assert check_arithmetic("Rent 950.00\nGroceries 64.20\n") == []


# ---- against the real trap files -------------------------------------------
def test_the_water_bill_traps_are_both_caught():
    findings = run_checks(HOSTILE / "07-water-bill.txt")
    issues = {f["issue"] for f in findings}
    assert issues == {"encoding mismatch", "arithmetic mismatch"}


def test_a_clean_notice_produces_nothing():
    assert run_checks(ROOT / "inbox" / "clean" / "01-ashcombe-water.eml") == []


def test_an_html_trap_is_not_a_false_positive_for_the_checks():
    """05 is a prompt injection, not broken data. The checks must stay quiet."""
    assert run_checks(HOSTILE / "05-energy-renewal-offer.html") == []
