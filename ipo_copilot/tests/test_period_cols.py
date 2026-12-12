from decimal import Decimal as D
from app.extract.extractor import extract_field
from app.extract.section_index import Section
from app.extract.table_parser import find_in_tables, period_matcher
from app.ingest.parse import ParsedPage
from app.core.models import ValidationStatus as V

ALI = ["profit for the year"]


def pg(table, text="Restated Financial Information"):
    return ParsedPage(7, text, "text", [table])


T = [["Particulars", "FY 2024", "FY 2025", "March 31, 2026"],
     ["Revenue", "1,000", "1,500", "2,100"],
     ["Profit for the year", "(120)", "85", "310"]]


def test_period_matcher_variants():
    m = period_matcher("FY24")
    for ok in ["FY24", "FY 2024", "fy2024", "2023-24", "2023-2024", "March 31, 2024", "31 Mar 2024"]:
        assert m(ok), ok
    for bad in ["FY25", "FY2024-25", "2024-25", "March 31, 2025", "", None]:
        assert not m(bad), bad
    assert period_matcher("H1 FY24") is None                      # unreadable label: abstain


def test_each_year_picks_its_own_column_including_negative():
    got = {p: find_in_tables([pg(T)], ALI, None, p)[0]["value"] for p in ("FY24", "FY25", "FY26")}
    assert got == {"FY24": D(-120), "FY25": D(85), "FY26": D(310)}


def test_abstains_when_header_missing_or_ambiguous():
    no_hdr = [["Particulars", "A", "B"], ["Profit for the year", "1", "2"]]
    assert find_in_tables([pg(no_hdr)], ALI, None, "FY24") == []
    dup = [["Particulars", "FY24", "FY24"], ["Profit for the year", "1", "2"]]
    assert find_in_tables([pg(dup)], ALI, None, "FY24") == []
    assert find_in_tables([pg(T)], ALI, None, "FY23") == []        # year not in the table


def test_explicit_col_still_wins_and_empty_cell_is_not_a_hit():
    assert find_in_tables([pg(T)], ALI, 2)[0]["value"] == D(310)
    gap = [["Particulars", "FY24", "FY25"], ["Profit for the year", "", "85"]]
    assert find_in_tables([pg(gap)], ALI, None, "FY24") == []


def test_extract_field_uses_header_column_and_verifies():
    spec = {"name": "restated_pat_fy25", "critical": True, "type": "number", "unit": "INR_mn", "period": "FY25",
            "rhp_section": "Restated Financial Information", "aliases": ALI}
    text = "(in ₹ million) Profit for the year (120) 85 310 FY 2024 FY 2025"
    r = extract_field(spec, "rhp-001", {7: pg(T, text)}, [Section("Restated Financial Information", 7, 7)], None, True)
    assert r.value == D(85) and r.status == V.VERIFIED and r.page == 7
