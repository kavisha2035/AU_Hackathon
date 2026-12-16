from app.generate.ic_note import build_note, extra_items
from app.core.models import ExtractedField, ValidationStatus as V
from app.extract.rhp_tables import _is_heading
from app.extract.extractor import load_fields
from app.extract.text_rows import find_in_text_rows
from app.ingest.parse import ParsedPage

EX = {"strengths": ["Leading defence technology solutions provider with proprietary technologies"], "strengths_page": 257,
      "strategies": ["Pursue strategic partnerships with OEMs"], "strategies_page": 263, "brlms": ["JM Financial Limited"],
      "objects": {"text": "The objects of the Offer are listing", "page": 139},
      "peers": [{"name": "Data Patterns (India) Limited", "basis": "Standalone", "revenue_inr_mn": "9247.70", "close_price": "4231.00", "pe": "87.29",
                 "eps_basic": "48.47", "eps_diluted": "48.47", "ronw_pct": "17.00", "nav": "310.08", "page": 146},
                {"name": "Zen", "basis": "Consolidated", "revenue_inr_mn": "1", "close_price": "2", "pe": "3", "eps_basic": "4", "eps_diluted": "5", "ronw_pct": None, "nav": "7", "page": 146}]}


def test_heading_filter_rejects_table_headers_and_figures():
    assert _is_heading("Sound financials with healthy performance")
    assert not _is_heading("Particulars Three months ended June 30, 2026 Fiscal 2026")
    assert not _is_heading("3,626.48 100.00 4,690.80 100.00")
    assert not _is_heading("Amount")


def test_extra_items_use_printed_values_only_and_na_is_not_a_number():
    peers = extra_items("peers", EX, {}, {})
    assert "P/E 87.29" in peers[0].text and "RoNW NA%" in peers[1].text or "RoNW NA" in peers[1].text
    assert extra_items("peers", {}, {}, {})[0].text.endswith("not found in the source documents)")
    assert "JM Financial Limited" in extra_items("objects", EX, {}, {})[1].text


def test_interim_items_are_marked_not_annualised_and_missing_stays_missing():
    f = ExtractedField(name="restated_pat_q1fy27", value=-177.37, unit="INR_mn", period="Q1FY27", status=V.VERIFIED, doc_id="rhp-001", page=94)
    out = extra_items("interim", {}, {}, {"restated_pat_q1fy27": f})
    assert any("NOT annualised" in i.text and "restated_pat_q1fy27" in i.text for i in out)
    assert any(i.text.startswith("ebitda_q1fy27: N/A") for i in out)


def test_interim_column_is_read_from_the_stub_header_only():
    pg = ParsedPage(page=94, text="For the three months ended\nJune 30,\n2026\nFor the year ended March 31,\n2026\n2025\n2024\nRevenue from Operations\n360.08\n3,626.48\n4,690.80\n4,281.89\n", tables=[], method="text")
    q = find_in_text_rows([pg], ["revenue from operations"], "Q1FY27")
    fy = find_in_text_rows([pg], ["revenue from operations"], "FY26")
    assert str(q[0]["value"]) == "360.08" and q[0]["period_months"] == 3
    assert str(fy[0]["value"]) == "3626.48"


def test_template_has_the_new_sections_and_interim_fields_are_in_catalogue():
    from app.generate.ic_note import load_template
    keys = [s["key"] for s in load_template("mainboard")["sections"]]
    assert {"objects", "strategies", "peers", "exposure", "annex_financials"} <= set(keys)
    assert keys.index("recommendation") < keys.index("annex_financials")
    names = {s["name"] for s in load_fields()}
    assert {"revenue_from_operations_q1fy27", "restated_pat_q1fy27", "industry_pe_average"} <= names
