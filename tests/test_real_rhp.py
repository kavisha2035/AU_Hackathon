"""Layouts learned from the real Tonbo RHP, reproduced with small synthetic fixtures, plus a regression test that
runs on the real file when it is present at the repository root."""
from decimal import Decimal as D
from pathlib import Path
import pytest, yaml
from app.audit.review import ReviewSession
from app.benchmark.gold_import import convert
from app.benchmark.metrics import extraction_accuracy
from app.core.models import ExtractedField, Role, ValidationStatus as V
from app.extract.extractor import extract_field, load_fields
from app.extract.section_index import Section, pages_for, parse_contents
from app.extract.text_rows import find_in_text_rows, find_patterns
from app.ingest.parse import ParsedPage

CONTENTS = """TABLE OF CONTENTS
SECTION I - GENERAL ........................ 1
DEFINITIONS AND ABBREVIATIONS ............ 1
CERTAIN CONVENTIONS, USE OF FINANCIAL INFORMATION AND MARKET DATA AND
CURRENCY OF PRESENTATION ....... 16
THE OFFER ....... 84
SUMMARY FINANCIAL INFORMATION ....... 86
CAPITAL STRUCTURE ....... 106
OBJECTS OF THE OFFER ....... 134
"""


def contents_pages():
    t = {1: "cover", 2: "x", 3: "x", 4: "blank", 5: CONTENTS}
    for printed in range(1, 140):                    # body pages carry their printed number first; offset = 5
        t[printed + 5] = f"{printed}\nbody"
    return t


def test_contents_page_index_wrapped_titles_and_printed_page_offset():
    idx = {s.title: s for s in parse_contents(contents_pages())}
    assert idx["CAPITAL STRUCTURE"].start == 111 and idx["CAPITAL STRUCTURE"].end == 138      # printed 106..133
    assert idx["OBJECTS OF THE OFFER"].start == 139
    assert "CERTAIN CONVENTIONS, USE OF FINANCIAL INFORMATION AND MARKET DATA AND CURRENCY OF PRESENTATION" in idx
    assert parse_contents({1: "no contents here"}) == []


def test_section_list_accepts_alternative_titles():
    idx = parse_contents(contents_pages())
    assert pages_for(idx, ["Basic Terms of the Offer", "Capital Structure"])[0] >= 89
    assert pages_for(idx, "Nope") == [] and pages_for(idx, ["Nope", "The Offer"]) != []


PL = """89
Particulars
For the period
ended June 30,
2026
For the year ended March 31,
2026
2025
2024
Revenue from Operations
360.08
3,626.48
4,690.80
4,281.89
Restated Profit for the year, net of Tax
(177.37)
508.80
727.57
685.43
Exceptional items
-
-
7.76
4.05
"""


def pg(text, n=94):
    return ParsedPage(n, text, "text", [])


def test_text_rows_pick_fiscal_year_column_and_skip_stub_period():
    al = ["restated profit for the year"]
    got = {p: find_in_text_rows([pg(PL)], al, p)[0]["value"] for p in ("FY24", "FY25", "FY26")}
    assert got == {"FY24": D("685.43"), "FY25": D("727.57"), "FY26": D("508.80")}
    assert find_in_text_rows([pg(PL)], al, "FY23") == []                      # year not in the header
    assert find_in_text_rows([pg(PL)], ["exceptional items"], "FY24")[0]["value"] == D("4.05")
    assert find_in_text_rows([pg(PL)], ["exceptional items"], "FY26") == []   # '-' is nil, never 0 or a guess


def test_text_rows_abstain_without_header_or_on_cell_count_mismatch():
    no_hdr = "Restated Profit for the year\n1.0\n2.0\n3.0\n"
    assert find_in_text_rows([pg(no_hdr)], ["profit"], "FY26") == []
    short = "For the year ended March 31,\n2026\n2025\n2024\nProfit for the year\n1.0\n2.0\n"
    assert find_in_text_rows([pg(short)], ["profit"], "FY26") == []


def test_patterns_value_placeholder_and_flattening():
    txt = "the Offer Price at the lower end of Price Band is\n₹[●] per Equity Share and at the higher end of the Price Band is ₹ 450 per"
    lo = find_patterns([pg(txt, 476)], ['lower end of (?:the )?Price Band is\\s*₹\\s*(\\[●\\]|[\\d,]+(?:\\.\\d+)?)'])
    hi = find_patterns([pg(txt, 476)], ['higher end of (?:the )?Price Band is\\s*₹\\s*(\\[●\\]|[\\d,]+(?:\\.\\d+)?)'])
    assert lo[0]["placeholder"] and lo[0]["value"] is None and hi[0]["value"] == "450"


SPECS = {f["name"]: f for f in load_fields()}


def run(name, text, tables=None, page=5, sections=None):
    spec = dict(SPECS[name]); spec["rhp_section"] = "S"
    p = {page: ParsedPage(page, text, "text", tables or [])}
    return extract_field(spec, "rhp-001", p, [Section("S", page, page)], None, True)


def test_placeholder_price_band_is_missing_with_reason_not_a_number():
    r = run("price_band_lower", "the lower end of Price Band is ₹[●] per Equity Share and the face value is ₹2")
    assert r.status == V.MISSING and r.value is None and "placeholder" in r.excerpt
    r2 = run("price_band_upper", "the higher end of the Price Band is ₹ 450 per Equity Share")
    assert r2.status == V.VERIFIED and r2.value == D(450)                       # works once the real band is printed


def test_fresh_issue_not_applicable_for_pure_ofs():
    r = run("fresh_issue_size", "Since the Offer is an Offer for Sale and our Company will not receive any proceeds from the Offer")
    assert r.status == V.NOT_APPLICABLE and r.value is None and r.page == 5
    s = ReviewSession("c", [r]); assert s.accept("fresh_issue_size", "rev", Role.REVIEWER).action == "accept"


def test_post_issue_shares_found_inside_table_cell_text_and_pledge_sentence():
    r = run("post_issue_shares", "E) ISSUED, SUBSCRIBED AND PAID-UP SHARE CAPITAL AFTER THE OFFER*\n1.\n57,282,100 Equity Shares of face value of ₹2 each\n114,564,200.00")
    assert r.status == V.VERIFIED and r.value == D(57282100)
    p = run("promoter_pledge", "As of the date of this Red Herring Prospectus, none of the Equity Shares held by our Promoters are pledged or are\notherwise encumbered. Set forth below")
    assert p.status == V.VERIFIED and "pledged" in p.value and "Set forth" not in p.value


def test_public_shareholding_never_taken_from_a_table_row_labelled_public():
    r = run("public_shareholding_post_issue", "x", tables=[[["(B) Public", "167", "48,000,000"]]])
    assert r.status == V.MISSING and r.value is None                           # 167 is a shareholder COUNT


def test_extraction_accuracy_na_text_and_provisional():
    F = lambda n, st, v=None: ExtractedField(name=n, value=v, status=st, doc_id="d", page=1 if v is not None else None)
    flds = [F("a", V.MISSING), F("b", V.NOT_APPLICABLE), F("c", V.VERIFIED, "None of the shares are pledged or encumbered."),
            F("d", V.VERIFIED, D(1)), F("e", V.MISSING)]
    gold = {"a": {"value": None}, "b": {"status": "not_applicable"},
            "c": {"value": "x", "contains": ["pledged", "encumbered"]}, "d": {"value": 2},
            "e": {"value": 5, "provisional": True}}
    r = extraction_accuracy(gold, flds)
    assert r.score == 75.0 and "1 provisional" in r.detail                      # d wrong; e excluded from the score
    assert {x["field"]: x["match"] for x in r.rows} == {"a": True, "b": True, "c": True, "d": False, "e": False}
    assert extraction_accuracy({"b": {"value": None}}, flds).score == 100.0     # N/A counts as 'no value' when null expected


def test_gold_import(tmp_path):
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active; ws.title = "Gold_Labels"
    ws.append(["Field_Name", "Type", "Gold_Value", "Expected_System_Result", "Gold_Confidence", "Source_Page_or_Location"])
    ws.append(["pb", "number", "Not disclosed in RHP (₹[●] placeholder)", "MISSING", "High", "cover"])
    ws.append(["fi", "number", "Not applicable (100% OFS)", "N/A", "High", "cover"])
    ws.append(["sh", "number", 57282100, "VERIFIED", "High", "p1"])
    ws.append(["pat", "number", 508.8, "VERIFIED", "High", "p2"])
    ws.append(["pub", "number", 48939500, "PROVISIONAL", "Medium", "p3"])
    ws.append(["pl", "text", "No pledge", "VERIFIED", "High", "p4"])
    x = tmp_path / "g.xlsx"; wb.save(x)
    g = convert(x)["fields"]
    assert g["pb"]["value"] is None and g["fi"]["status"] == "not_applicable"
    assert g["sh"]["value"] == 57282100 and g["pat"]["value"] == 508.8
    assert g["pub"]["provisional"] and g["pl"]["contains"] is None


RHP = Path(__file__).resolve().parents[1] / "Red-Herring-Prospectus.pdf"


@pytest.mark.skipif(not RHP.exists(), reason="real RHP not present at repository root")
def test_real_tonbo_rhp_matches_gold(tmp_path):
    from app.benchmark.run import run as bench
    spec = Path(__file__).resolve().parents[1] / "benchmark" / "tonbo" / "spec.yaml"
    res = {r.criterion: r for r in bench(spec, tmp_path)}
    ex = res["extraction_accuracy"]
    assert ex.score == 100.0, [r for r in ex.rows if not r["match"] and not r["provisional"]]
    assert res["source_traceability"].passed
    got = {r["field"]: r["page_got"] for r in ex.rows}
    assert got["restated_pat_fy26"] == 94 and got["post_issue_shares"] == 111 and got["promoter_pledge"] == 119
