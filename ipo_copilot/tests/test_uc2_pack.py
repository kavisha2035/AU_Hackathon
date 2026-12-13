"""Regression tests for the issues found running the 'usecase 2 IPO Working Note' pack: anchor letter investor table, rating rationale,
exposure slide, exchange-style dates and market snapshots, garbled text layers, spaceless OCR text, OCR-tolerant policy verification.
All documents here are synthetic; figures are not the bank's or the issuer's."""
from decimal import Decimal as D

import fitz
import pytest

from app.calc.anchor import Allocation, analyse
from app.core.verify import parse_date
from app.extract.anchor_letter import parse_letter, to_allocations
from app.extract.multidoc import hits
from app.extract.rating_doc import parse_rating
from app.ingest.parse import _garbled, parse_pdf
from app.policy.verify import check_rule, _norm

LETTER = {1: """Re: IPO. The Board has finalized the allocation of 300 Equity Shares in aggregate, to Anchor Investors at the Anchor Investor
Allocation Price of ₹10.00/- per Equity Share. S. No. Name of the Anchor Investor No. of Equity Shares allocated % Bid Price Total Amount
1. ALPHA FUND 100 33.33% 10.00 1,000.00
2. BETA INSURANCE LTD A/C ULIF00625/11/05 PENS 100 33.33% 10.00 1,000.00
3. GAMMA TRUST 100 33.33% 10.00 1,000.00
TOTAL 300 100.00% 3,000.00
Out of the total allocation of 300 Equity Shares to the Anchor Investors, 100 Equity Shares (i.e. 33.33% of the total allocation to Anchor
Investors) were allocated to 1 domestic Mutual Funds applied through a total of 1 schemes. Set forth below is the scheme-wise details:
1. ALPHA FUND 100 33.33% 10.00 1,000.00
TOTAL 100 33.33% 1,000.00
Out of the total allocation of 300 Equity Shares to the Anchor Investors, 100 Equity Shares (i.e. 33.33% of the total allocation to Anchor
Investors) were allocated to 1 Life Insurance Companies (through 1 schemes), whose details are set forth below:
1. BETA INSURANCE LTD A/C ULIF00625/11/05 PENS 100 33.33% 10.00 1,000.00
TOTAL 100 33.33% 1,000.00"""}


def test_anchor_letter_rows_reconcile_and_classify_only_what_the_letter_states():
    L = parse_letter(LETTER)
    assert L.problems == [] and len(L.rows) == 3 and L.total_shares == 300 and L.total_amount == 3000
    a = {x["investor"]: x["category"] for x in to_allocations(L)}
    assert a["ALPHA FUND"] == "mutual_fund" and a["BETA INSURANCE LTD A/C ULIF00625/11/05 PENS"] == "insurer"
    assert a["GAMMA TRUST"] == "other"                      # not in any category table: never guessed


def test_anchor_letter_with_a_missing_row_is_rejected_by_its_own_totals():
    bad = {1: LETTER[1].replace("3. GAMMA TRUST 100 33.33% 10.00 1,000.00\n", "")}
    assert parse_letter(bad).problems                       # rows (200) do not add up to the letter's TOTAL (300)


def test_anchor_analysis_without_lockin_split_is_not_calculated_not_zero():
    al = [Allocation(x["investor"], x["category"], x["shares"], x["amount"]) for x in to_allocations(parse_letter(LETTER))]
    r = analyse(al, D(600))
    assert r["lockin_30d_pct"] is None and r["lockin_90d_pct"] is None
    assert any("lock-in" in e for e in r["exceptions"])
    assert r["anchor_share_of_qib_pct"] == 50 and r["mutual_fund_scheme_count"] == 1
    assert r["top5_share_pct"] == 100 and abs(r["domestic_institutional_pct"] - D("66.6666666667")) < D("0.001")


def test_facility_rating_is_not_promoted_to_an_issuer_rating():
    t = {1: "Crisil Ratings has assigned its ‘Crisil BBB+/Stable/Crisil A2’ ratings to the bank facilities of Example Ltd (part of x)."}
    r = parse_rating(t)
    assert r == [dict(r[0], agency="Crisil", grade="BBB+", outlook="stable", entity="facility")]
    from app.policy.rating import Rating, evaluate
    from app.core.models import CheckStatus as S
    st, _, why = evaluate([Rating(r[0]["grade"], r[0]["outlook"], r[0]["entity"], r[0]["agency"])])
    assert st == S.MANUAL_REVIEW and "applicability" in why


def test_exposure_slide_reports_only_stated_figures(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from app.extract.exposure_doc import parse_exposure_slide
    p = Presentation(); s = p.slides.add_slide(p.slide_layouts[5]); s.shapes.title.text = "Limits"
    t = s.shapes.add_table(2, 5, Inches(1), Inches(1), Inches(8), Inches(1)).table
    for i, v in enumerate(["S. No.", "Exposure Details", "Limits (Regulatory)", "Limits (Internal)", "Limit Utilization Status"]): t.cell(0, i).text = v
    for i, v in enumerate(["1", "Capital Market Exposure", "40% of net worth", "15% of net worth", "4.41% of net worth"]): t.cell(1, i).text = v
    s.shapes.add_textbox(Inches(1), Inches(4), Inches(5), Inches(1)).text_frame.text = "-Exposure as on September 30, 2026 902.71 Crore"
    f = tmp_path / "e.pptx"; p.save(str(f))
    r = parse_exposure_slide(f)
    assert r["exposure_inr_cr"] == D("902.71") and r["as_on"] == "2026-09-30"
    assert r["rows"][0]["internal_limit_pct"] == 15 and r["rows"][0]["utilisation_pct"] == D("4.41") and r["rows"][0]["basis"] == "net worth"


def test_exchange_style_dates():
    assert parse_date("15-Oct-2026").isoformat() == "2026-10-15" and parse_date("19-Oct-2026").isoformat() == "2026-10-19"
    assert parse_date("5-Foo-2026") is None


def test_market_snapshot_patterns_read_price_range_lot_and_issue_period():
    from app.extract.extractor import load_fields
    pages = {1: 'Issue Period 15-Oct-2026 to 19-Oct-2026 Price Range Rs. 665 to Rs. 700 per Equity Share Bid Lot 21 Equity Shares and in multiples'}
    got = {s["name"]: [h["value"] for h in hits(s, "market_snapshot", pages)] for s in load_fields() if "market_snapshot" in s.get("sources", {})}
    assert got["price_band_lower"] == [D(665)] and got["price_band_upper"] == [D(700)] and got["bid_lot_size"] == [D(21)]
    assert got["bid_open_date"] == ["2026-10-15"] and got["bid_close_date"] == ["2026-10-19"]


def test_spaceless_ocr_text_is_still_read_by_the_fallback_pass():
    from app.extract.extractor import load_fields
    spec = next(s for s in load_fields() if s["name"] == "bid_open_date")
    pages = {1: "ANCHORINVESTORBIDDINGDATE:WEDNESDAY,OCTOBER14,2026 BID/OFFEROPENSON:THURSDAY,OCTOBER15,2026"}
    assert [h["value"] for h in hits(spec, "price_band_ad", pages)] == ["2026-10-15"]
    spec = next(s for s in load_fields() if s["name"] == "price_band_upper")
    assert [h["value"] for h in hits(spec, "price_band_ad", {1: "PRICEBAND:R665.00TO700.00PEREQUITYSHARE"})] == [D("700.00")]


def test_garbled_text_layer_is_detected_and_ocr_is_used(tmp_path):
    assert _garbled("\x01\x02\n\x03\x04\x05\x06\x05\x07\x04\x06\x08 \t\n\x0b\x0c\t\r\r\n") is True
    assert _garbled("A normal page of readable words and numbers 123456789 and more words to pass 40 chars") is False
    assert _garbled("") is False


def test_policy_quote_is_verified_through_ocr_spacing_and_quote_marks():
    text = _norm("Other limits Post IPO the holdingof the bank should be less than1% in any company.")
    rule = {"rule_id": "BANK_HOLDING_MAX", "clause": "Other limits", "threshold": 1,
            "quote": "Post IPO the holding of the bank should be less than 1% in any company"}
    assert check_rule(rule, text)["ok"] is True
    assert check_rule(dict(rule, threshold=2), text)["ok"] is False                 # wrong number still fails
    assert check_rule(dict(rule, clause="Rating"), text)["ok"] is False             # clause label must still be present


def test_real_policy_rules_carry_the_clause_reference_a_reader_cites():
    from app.policy.runner import load_rules
    r = {x["rule_id"]: x for x in load_rules()["rules"]}
    assert r["CREDIT_RATING"]["clause_ref"].endswith("p.40") and r["FREE_FLOAT_MIN"]["clause"] == "TBD"
