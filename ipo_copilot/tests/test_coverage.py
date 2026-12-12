"""Mandatory-field coverage: manifest consistency, per-field patterns on SYNTHETIC text (generic issuer 'Acme', invented numbers),
nil/footnote/part-year handling, and the coverage report. No document or value from any real issuer is used here."""
import re
from decimal import Decimal
from pathlib import Path

import fitz
import pytest

from app.benchmark import coverage as C
from app.extract import multidoc as M
from app.extract.extractor import load_fields
from app.extract.text_rows import find_in_text_rows
from app.ingest.parse import ParsedPage

SPECS = {s["name"]: s for s in load_fields()}


def hits(field, doc_type, text, page=1):
    return M.hits(SPECS[field], doc_type, {page: M.normalise_text(text)})


def vals(field, doc_type, text):
    return [h["value"] for h in hits(field, doc_type, text)]


# ---- the manifest ---------------------------------------------------------------------------------------
def test_manifest_covers_every_catalogue_field_exactly_once_and_every_gap_has_a_reason():
    assert C.check_manifest(load_fields(), C.load_manifest()) == []


def test_manifest_has_all_problem_statement_categories():
    assert {"issuer", "issue", "financial", "valuation", "market", "risk", "objects_of_issue", "anchor"} <= set(C.load_manifest())


def test_manifest_check_catches_problems():
    specs = [{"name": "a"}, {"name": "b"}]
    errs = C.check_manifest(specs, {"x": [{"concept": "c1", "fields": ["a", "zz"]}, {"concept": "c2", "gap": ""}, {"concept": "c3", "fields": ["a"]}]})
    text = " ".join(errs)
    assert "unknown field zz" in text and "neither fields nor a gap reason" in text and "listed twice" in text and "field b is not in the coverage manifest" in text


def test_every_new_field_names_its_source_document_types():
    for n, s in SPECS.items():
        assert s.get("rhp_section") or s.get("sources"), n
        for t in s.get("sources", {}):
            assert t in M.EXTERNAL_TYPES, (n, t)


def test_no_issuer_specific_text_in_the_catalogue_or_the_extraction_code():
    forbidden = re.compile(r"tonbo|kalyanasundaram|kfin|jm financial|iifl|frost|ceaq|sarnoff|vinimaya|bharat electronics|data patterns", re.I)
    root = Path(__file__).resolve().parent.parent
    files = [root / "config" / "mandatory_fields.yaml", root / "config" / "field_coverage.yaml"] + list((root / "app" / "extract").rglob("*.py")) + list((root / "app" / "ingest").rglob("*.py")) + [root / "app" / "benchmark" / "coverage.py"]
    bad = [str(f.relative_to(root)) for f in files if forbidden.search(f.read_text(encoding="utf-8"))]
    assert bad == []


# ---- per-field patterns on synthetic text -----------------------------------------------------------------
COVER = ("Our Company was originally incorporated as “Acme Private Limited” under the Companies Act, 1956, pursuant to a certificate of "
         "incorporation dated March 5, 1999, issued by the RoC. Registered Office: 1 Main Road, Pune 411001, India Corporate Office: 12 Park Road, "
         "Pune 411001, India Contact Person: Jane Roe, Company Secretary and Compliance Officer; Tel: +91 20 1111 E-mail: cs@acme.example; "
         "Website: www.acme.example; Corporate Identity Number: U11111MH1999PLC000001 OUR PROMOTERS: A ONE AND B TWO INITIAL PUBLIC OFFER OF")


@pytest.mark.parametrize("field,exp", [("date_of_incorporation", "1999-03-05"), ("corporate_office", "12 Park Road, Pune 411001, India"),
                                       ("compliance_officer", "Jane Roe"), ("issuer_email", "cs@acme.example"), ("issuer_website", "www.acme.example"),
                                       ("promoters_names", "A ONE AND B TWO")])
def test_issuer_fields_from_the_cover(field, exp):
    assert vals(field, "prospectus", COVER) == [exp]


def test_auditor_registrar_eligibility_and_exchanges():
    assert vals("statutory_auditor", "prospectus", "the statutory auditors of our Company, namely, Smith & Co, Chartered Accountants") == ["Smith & Co"]
    assert vals("registrar_to_offer", "prospectus", "REGISTRAR TO THE OFFER NAME OF THE REGISTRAR CONTACT PERSON TELEPHONE AND E-MAIL Alpha Registry Limited John Tel: 1") == ["Alpha Registry Limited"]
    assert vals("eligibility_regulation", "prospectus", "is made pursuant to Regulation 6(2) of the Securities and Exchange Board of India (Issue of Capital and") == ["Regulation 6(2)"]
    t = "proposed to be listed on the Stock Exchanges, being Beta Exchange Limited (“BSE”) and Gamma National Exchange Limited (“NSE”, and together"
    assert vals("listing_exchanges", "prospectus", t) == ["Beta Exchange Limited (“BSE”) and Gamma National Exchange Limited"]
    assert vals("designated_stock_exchange", "prospectus", "For the purposes of the Offer, NSE shall be the Designated Stock Exchange.") == ["NSE"]
    assert vals("designated_stock_exchange", "basis_of_allotment", "approved by the Designated Stock Exchange, being BSE and has") == ["BSE"]


def test_offer_structure_with_indian_grouping_and_footnote_marks():
    t = ("INCLUDING A PREMIUM OF ₹498.00 PER EQUITY SHARE Bid Lot 30 Equity Shares of face value ₹2 each A discount of ₹ 45.00 per Equity Share was offered to "
         "Eligible Employees Bidding in the Employee Reservation Portion Net Offer 1,20,00,000* Equity Shares of face value of ₹2 each "
         "A) QIB Portion(3)(5) 60,00,000*# Equity Shares bearing face value B) Non-Institutional Portion (4) 18,00,000* Equity Shares C) Retail Portion(7) 42,00,000* Equity Shares")
    assert vals("premium_per_share", "prospectus", t) == [Decimal("498.00")] and vals("bid_lot_size", "prospectus", t) == [30]
    assert vals("employee_discount_per_share", "prospectus", t) == [45] and vals("net_offer_shares", "prospectus", t) == [12000000]
    assert vals("qib_portion_shares", "prospectus", t) == [6000000] and vals("nii_portion_shares", "prospectus", t) == [1800000]
    assert vals("retail_portion_shares", "prospectus", t) == [4200000]


def test_a_placeholder_is_never_a_value_for_the_new_fields():
    for f, dt, t in [("bid_lot_size", "prospectus", "Bid Lot [●] Equity Shares"), ("premium_per_share", "prospectus", "INCLUDING A PREMIUM OF ₹[●] PER EQUITY SHARE"),
                     ("pe_basic_at_floor", "prospectus", "Based on basic EPS for Fiscal 2026 [●] [●]")]:
        assert vals(f, dt, t) == [], f


def test_valuation_fields_across_the_three_documents_that_state_them():
    t = ("Based on basic EPS for Fiscal 2026 10.5 12.5 Based on diluted EPS for Fiscal 2026 9.5 11.5 "
         "Particulars P/E Ratio# Highest 90.1 Lowest 20.2 Average 55.15 RoNW (%)# Weight# March 31, 2026 9.75 3 March 31, 2025 20.20 2 Weighted Average 14.40")
    exp = {"pe_basic_at_floor": 10.5, "pe_basic_at_cap": 12.5, "pe_diluted_at_floor": 9.5, "pe_diluted_at_cap": 11.5,
           "industry_pe_highest": 90.1, "industry_pe_lowest": 20.2, "industry_pe_average": 55.15}
    for f, v in exp.items():
        for dt in ("prospectus", "basis_for_offer_price"):
            assert vals(f, dt, t) == [Decimal(str(v))], (f, dt)
        assert f not in ("weighted_average_ronw_pct",)
    assert vals("weighted_average_ronw_pct", "basis_for_offer_price", t) == [Decimal("14.40")]
    ad = "THE AVERAGE INDUSTRY PEER GROUP P/E RATIO OF 55.15 TIMES. WEIGHTED AVERAGE RETURN ON NET WORTH FOR LAST THREE FISCAL YEARS IS 14.40%"
    assert vals("industry_pe_average", "price_band_ad", ad) == [Decimal("55.15")] and vals("weighted_average_ronw_pct", "price_band_ad", ad) == [Decimal("14.40")]


def test_market_cap_floor_and_cap_columns_are_not_swapped():
    t = "Post-Offer market capitalization of the Company 5,000,000 3,325.00 5,000,000 3,500.00"
    assert vals("post_offer_mcap_at_floor_inr_mn", "price_band_ad", t) == [Decimal("3325.00")]
    assert vals("post_offer_mcap_at_cap_inr_mn", "price_band_ad", t) == [Decimal("3500.00")]


def test_litigation_nil_is_a_stated_zero_with_a_citation_and_counts_are_read_in_order():
    t = "Company Against our Company Nil 6 Nil N.A. 1# 35.62 By our Company Nil N.A."
    got = {f: hits(f, "prospectus", t) for f in ("litigation_criminal_against_company", "litigation_tax_against_company",
                                                  "litigation_regulatory_against_company", "litigation_amount_against_company_inr_mn")}
    assert [got[f][0]["value"] for f in got] == [0, 6, 0, Decimal("35.62")]
    assert got["litigation_criminal_against_company"][0]["cited"] is True            # "Nil" printed on the page is the citation


def test_offer_expenses_contingent_liabilities_and_no_proceeds():
    assert vals("offer_expenses_inr_mn", "prospectus", "The Offer expenses are estimated to be approximately ₹476.64 million. The") == [Decimal("476.64")]
    t = "Particulars Amount as on June 30, 2026 Bank Guarantee 1.50 Other 2.50 Total 4.00 Notes: Our Company has not provided"
    assert vals("contingent_liabilities_total_inr_mn", "prospectus", t) == [Decimal("4.00")]
    from app.extract.text_rows import find_patterns
    pg = ParsedPage(page=1, method="text", text="Since the Offer is an Offer for Sale and our Company will not receive any proceeds from the Offer")
    assert list(find_patterns([pg], SPECS["proceeds_to_company_inr_mn"]["na_patterns"]))


def test_anchor_fields_and_the_category_table_with_a_dropped_cell():
    t = ("have allocated 36,48,013 Equity Shares to 25 Anchor Investors (through 43 Applications) at the Anchor Investor Offer Price of ₹ 700 "
         "CATEGORY FIS/BANKS MF'S IC'S NBFC'S AIF FPC/FPI INS PF OTHERS TOTAL Anchor - 2,105,565 285,810 228,606 1,028,032 - - - 3,648,013 The Board of Directors")
    t2 = "Anchor Investor Bidding Date Wednesday, October 14, 2026"
    assert vals("anchor_shares", "basis_of_allotment", t) == [3648013] and vals("anchor_investors", "basis_of_allotment", t) == [25]
    assert vals("anchor_applications", "basis_of_allotment", t) == [43] and vals("anchor_price", "basis_of_allotment", t) == [700]
    cat = {k: vals(k, "basis_of_allotment", t) for k in ("anchor_alloc_fis_banks_shares", "anchor_alloc_mf_shares", "anchor_alloc_ic_shares",
                                                          "anchor_alloc_nbfc_shares", "anchor_alloc_aif_shares", "anchor_alloc_row_total_shares")}
    assert [v[0] for v in cat.values()] == [0, 2105565, 285810, 228606, 1028032, 3648013]
    assert sum(v[0] for k, v in cat.items() if k != "anchor_alloc_row_total_shares") == cat["anchor_alloc_row_total_shares"][0]
    assert vals("anchor_bidding_date", "price_band_ad", t2) == ["2026-10-14"]
    lock = "50% of the Equity Shares Allotted to Anchor Investors under the Anchor Investor Portion shall be locked-in for a period 90 days from the date of Allotment and"
    assert vals("anchor_lockin_terms", "prospectus", lock)[0].startswith("50% of the Equity Shares Allotted to Anchor Investors")


def test_first_pages_limit_keeps_other_issuers_tables_out_of_the_value():
    s = SPECS["employee_discount_per_share"]; txt = "A discount of ₹45.00 per Equity Share was offered to Eligible Employees Bidding in the Employee Reservation Portion"
    other = txt.replace("45.00", "999.00")
    assert [h["value"] for h in M.hits(s, "prospectus", {2: txt, 400: other})] == [45]


# ---- the text-row reader: footnote marks and a part-year column ---------------------------------------------
def page(lines):
    return ParsedPage(page=1, method="text", text="\n".join(lines))


def test_part_year_column_with_a_footnote_mark_is_not_taken_for_a_fiscal_year():
    lines = ["Particulars", "As at and for the", "three months", "ended June 30,", "2026*", "As at and for the Fiscal ended", "March 31,", "2026", "March 31,",
             "2025", "March 31,", "2024", "EBITDA (in ₹ million)", "(130.37)", "1,046.18", "1,390.64", "1,123.24",
             "Return on Net Worth (%)", "(3.25)", "9.75", "20.20", "52.72"]
    for per, exp in (("FY26", "1,046.18"), ("FY25", "1,390.64"), ("FY24", "1,123.24")):
        r = find_in_text_rows([page(lines)], ["ebitda (in"], per)
        assert r and r[0]["value"] == Decimal(exp.replace(",", "")), per
    assert find_in_text_rows([page(lines)], ["return on net worth (%)"], "FY26")[0]["value"] == Decimal("9.75")


def test_header_cue_nearest_the_year_decides_when_a_label_mentions_both():
    lines = ["Notes on March 31, 2026 balances", "Particulars three months ended June 30,", "2026*", "For the year ended March 31,", "2026", "March 31,", "2025",
             "Net Worth (in ₹ million)", "5.00", "10.00", "9.00"]
    assert find_in_text_rows([page(lines)], ["net worth (in"], "FY26")[0]["value"] == Decimal("10.00")


# ---- coverage report -----------------------------------------------------------------------------------------
def pdf(path, pages, toc=None):
    d = fitz.open()
    for t in pages:
        d.new_page().insert_text((30, 50), t, fontsize=6)
    if toc:
        d.set_toc(toc)
    d.save(str(path)); return path


def test_coverage_report_keeps_missing_and_not_applicable_separate_and_lists_gaps(tmp_path, monkeypatch):
    pdf(tmp_path / "rhp.pdf", ["Basic Terms of the Offer", "Capital Structure"], [[1, "Basic Terms of the Offer", 1], [1, "Capital Structure", 2]])
    pdf(tmp_path / "pr.pdf", ["Offer Price Bid Lot 30 Equity Shares Cut-Off Price Offer Price, being Rs. 55 per Equity Share Price"])
    (tmp_path / "spec.yaml").write_text("documents:\n  - {path: rhp.pdf, doc_type: rhp}\n  - {path: pr.pdf, doc_type: prospectus}\n", encoding="utf-8")
    assert C.main([str(tmp_path / "spec.yaml"), "--out", str(tmp_path / "out")]) == 0
    import json
    cov = json.loads((tmp_path / "out" / "coverage.json").read_text(encoding="utf-8"))
    st = {r["field"]: r for r in cov["rows"]}
    assert st["offer_price"]["status"] == "EXTRACTED" and st["offer_price"]["doc"] == "prospectus-001" and st["offer_price"]["page"] == 1
    assert st["bid_lot_size"]["status"] == "EXTRACTED" and st["bid_lot_size"]["value"] == "30"
    assert st["anchor_price"]["status"] == "MISSING" and "not found in" in st["anchor_price"]["note"]
    assert {r["status"].split(" ")[0] for r in cov["rows"]} <= {"EXTRACTED", "MISSING", "NOT_APPLICABLE", "LOW_CONFIDENCE", "CONFLICT"}
    assert cov["gaps"] and all(g["reason"] for g in cov["gaps"])
    total = sum(c["fields"] for c in cov["summary"].values())
    assert total == len(SPECS) == len(cov["rows"])
    assert all(sum(c[k] for k in ("EXTRACTED", "LOW_CONFIDENCE", "CONFLICT", "MISSING", "NOT_APPLICABLE")) == c["fields"] for c in cov["summary"].values())
    md = (tmp_path / "out" / "coverage.md").read_text(encoding="utf-8")
    assert "NOT_APPLICABLE" in md and "Not implemented:" in md


def test_cli_refuses_to_run_with_a_broken_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "load_manifest", lambda path=C.MANIFEST: {"x": [{"concept": "c", "fields": ["nope"]}]})
    (tmp_path / "s.yaml").write_text("documents: []\n", encoding="utf-8")
    assert C.main([str(tmp_path / "s.yaml"), "--out", str(tmp_path / "o")]) == 2


def test_an_iso_date_value_is_cited_only_when_the_page_prints_that_calendar_date():
    from app.core.verify import citation_ok
    assert citation_ok("1999-03-05", "dated March 5, 1999, issued by") and citation_ok("1999-03-05", "on 5th March 1999 the")
    assert not citation_ok("1999-03-05", "dated March 6, 1999") and not citation_ok("1999-03-05", "5 1999 03")
    assert citation_ok("Mumbai", "Registered in Mumbai")          # ordinary text citations are unchanged


def test_a_stated_zero_is_cited_by_nil_and_only_zero_gets_that_allowance():
    from decimal import Decimal as D
    from app.core.verify import citation_ok
    assert citation_ok(D(0), "Criminal proceedings Nil Tax 6") and not citation_ok(D(0), "Criminal proceedings 3 Tax 6")
    assert not citation_ok(D(5), "Criminal proceedings Nil Tax 6")
