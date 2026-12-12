from decimal import Decimal as D

import pytest

from app.core.models import ValidationStatus as V
from app.extract.extractor import extract_field
from app.extract.section_index import Section
from app.ingest.parse import ParsedPage
from app.extract.units import convert, detect_unit, detect_unit_near, is_money_unit


@pytest.mark.parametrize("text,unit", [
    ("(in ₹ million, unless otherwise stated)", "INR_mn"),
    ("(₹ in millions)", "INR_mn"),
    ("(Rs. in lakhs)", "INR_lakh"),
    ("₹ in lakh", "INR_lakh"),
    ("(₹ in crore)", "INR_cr"),
    ("Rs. in crores", "INR_cr"),
    ("INR thousand", "INR_thousand"),
    ("(in ₹ thousands)", "INR_thousand"),
    ("(in million)", "INR_mn"),
    ("(INR in billion)", "INR_bn"),
])
def test_detects_each_unit(text, unit):
    i = detect_unit(text)
    assert i.status == "ok" and i.unit == unit


def test_ambiguous_and_missing():
    assert detect_unit("in ₹ million and also ₹ crore").status == "ambiguous"
    assert detect_unit("issue size of ₹ 2,000 crore").status == "missing"     # running text, not a table unit
    assert detect_unit("shares in million shares").status == "missing"
    assert detect_unit("").status == "missing"


def test_lookback_to_continuation_page():
    pages = {4: "Statement (in ₹ crore)", 5: "Profit 10 20", 9: "Other"}
    assert detect_unit_near(pages, 5).unit == "INR_cr"
    assert detect_unit_near(pages, 9).status == "missing"


def test_convert_exact_and_money_flag():
    assert convert(D(1000), "INR_mn", "INR_cr") == D(100)
    assert convert(D(5), "INR_cr", "INR_lakh") == D(500)
    assert convert(D(2500), "INR_thousand", "INR_mn") == D("2.5")
    assert convert(D(1), "INR_bn", "INR_mn") == D(1000)
    assert convert(D(7), "INR_mn", "INR_mn") == D(7)
    assert is_money_unit("INR_cr") and not is_money_unit("shares") and not is_money_unit(None)


def _run(page_text, unit="INR_mn"):
    spec = {"name": "x", "critical": True, "type": "number", "unit": unit, "rhp_section": "S",
            "aliases": ["total revenue"], "patterns": [r"Total revenue\s+([\d,\.]+)"]}
    pg = ParsedPage(3, page_text, "text", [])
    return extract_field(spec, "d", {3: pg}, [Section("S", 3, 3)], None, True)


def test_extractor_converts_crore_page_to_configured_million():
    r = _run("(₹ in crore)\nTotal revenue 12.5")
    assert r.value == D("125") and r.source_unit == "INR_cr" and r.status == V.VERIFIED and "converted" in r.unit_note


def test_extractor_lakh_page():
    r = _run("(Rs. in lakhs)\nTotal revenue 500")
    assert r.value == D(50)


def test_extractor_same_unit_not_converted():
    r = _run("(in ₹ million)\nTotal revenue 12.5")
    assert r.value == D("12.5") and r.unit_note is None


def test_extractor_missing_unit_goes_to_review():
    r = _run("Total revenue 12.5")
    assert r.status == V.LOW_CONFIDENCE and "confirm the unit" in r.unit_note and r.value == D("12.5")


def test_extractor_ambiguous_unit_goes_to_review():
    r = _run("(in ₹ million) and (₹ in crore)\nTotal revenue 12.5")
    assert r.status == V.LOW_CONFIDENCE and "ambiguous" in r.unit_note
