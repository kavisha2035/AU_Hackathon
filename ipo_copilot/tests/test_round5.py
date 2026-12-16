from decimal import Decimal as D
from app.core.models import CheckStatus as S
from app.generate.ic_note import pdf_safe
from app.policy.runner import IPOInputs, Exposure, Scenario, load_rules, run_all, overall_result


def test_gate_blocks_only_unverified_rules_and_overall_is_partial():
    cfg = load_rules()
    inp = IPOInputs(price_lo=D(665), price_hi=D(700), post_issue_shares=D(57282100), public_shares=None, pats=[D(1), D(2), D(3)],
                    ofs_shares=D(12174046), lot=D(21))
    t, reason = run_all(inp, [], Exposure(), cfg, cfg["policy_checksum"])
    by = {x.rule_id: x for x in t}
    assert by["MIN_MCAP"].status == S.PASS and by["PROFITABILITY"].status == S.PASS      # verified rules keep their result
    assert by["FREE_FLOAT_MIN"].status == S.NOT_VERIFIABLE and "indicative, unverified" in by["FREE_FLOAT_MIN"].actual
    assert by["RBI_DEFAULTER"].status == S.NOT_VERIFIABLE and "RBI_DEFAULTER" in reason     # counts as unverified
    assert overall_result(reason) == "PARTIAL" and overall_result(None) == "COMPLETE"
    t2, r2 = run_all(inp, [], Exposure(), cfg, "sha256:other")                            # policy identity unknown: everything blocked
    assert all(x.status == S.MANUAL_REVIEW for x in t2) and overall_result(r2) == "BLOCKED"


def test_pdf_text_has_no_question_marks_for_curly_quotes():
    assert pdf_safe("CECILIA D’SOUZA (“BSE”) ₹5") == 'CECILIA D\'SOUZA ("BSE") Rs 5'


def test_ocr_result_is_cached_by_image_hash(tmp_path, monkeypatch):
    from app.ingest import ocr
    monkeypatch.setenv("IPO_OCR_CACHE_DIR", str(tmp_path)); monkeypatch.setattr(ocr, "_installed", False)
    calls = []

    def eng(png):
        calls.append(1); return [ocr.OCRLine("hello", 0.9, 0, 0, 10, 5)]
    a = ocr._cached(b"pngbytes", eng); b = ocr._cached(b"pngbytes", eng)
    assert len(calls) == 1 and a[0].text == b[0].text == "hello"
    ocr._cached(b"other", eng); assert len(calls) == 2


def test_proposal_lines_match_the_hand_calculation():
    from app.generate.ic_note import proposal_items
    from app.policy.runner import shares_for
    s = Scenario("A", D(5_950_000_000), D(25))
    mx, al = shares_for(s, D(700), D(21))
    assert (mx, al) == (D(8_499_981), D(339_990))
    t = " ".join(i.text for i in proposal_items(dict(name="A", bid=s.amount, multiple=s.multiple, price=D(700), lot=D(21), max_shares=mx,
                                                     allot_shares=al, post_issue_shares=D(57_282_100))))
    assert "8,499,981" in t and "339,990" in t and "23.80 cr" in t and "0.5935%" in t and "not a decision" in t


def test_industry_group_limit_tests_expected_allotment_against_50cr():
    from app.policy import engine as pe
    r = pe.allotment_limit("INDUSTRY_GROUP_MAX", D(5_950_000_000) / D(25), None, D(50) * D("1e7"), "A")
    assert r.status == S.PASS and r.actual == "allotment 23.80cr" and "not entered" in r.note
    assert pe.allotment_limit("INDUSTRY_GROUP_MAX", D("6e8"), None, D("5e8"), "A").status == S.FAIL


def test_workbook_has_interim_and_peers_sheets_with_live_formulas(tmp_path):
    from openpyxl import load_workbook
    from app.core.models import ExtractedField, ValidationStatus as V
    from app.generate.working import write_working
    f = lambda n, v, u="INR_mn": ExtractedField(name=n, value=D(v), unit=u, status=V.VERIFIED, doc_id="rhp-001", page=94)
    flds = [f("revenue_from_operations_q1fy27", "360.08"), f("ebitda_q1fy27", "-130.37"), f("revenue_from_operations_fy26", "3626.48"),
            f("ebitda_fy26", "1046.18"), f("industry_pe_average", "81.62", "times")]
    peers = [dict(name="Our Company", basis="Consolidated", revenue_inr_mn="3626.48", face_value="2", close_price=None, pe=None, eps_basic="9.19",
                  eps_diluted="8.88", ronw_pct="9.75", nav="96.57", page=146),
             dict(name="P1", basis="Standalone", revenue_inr_mn="1", face_value="2", close_price="3", pe="80", eps_basic="1", eps_diluted="1", ronw_pct=None, nav="5", page=146),
             dict(name="P2", basis="Standalone", revenue_inr_mn="1", face_value="2", close_price="3", pe="83.24", eps_basic="1", eps_diluted="1", ronw_pct=None, nav="5", page=146)]
    write_working(tmp_path / "w.xlsx", flds, {}, [], {}, [], None, [], extras={"peers": peers})
    wb = load_workbook(tmp_path / "w.xlsx")
    assert "Interim" in wb.sheetnames and "Peers" in wb.sheetnames
    iv = wb["Interim"]
    assert "NOT annualised" in iv["B1"].value and iv["B2"].value == 360.08 and iv["B3"].value == -130.37 and iv["B4"].value == "MISSING"
    cells = [c.value for row in wb["Interim"].iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]
    cells += [c.value for row in wb["Peers"].iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]
    assert cells and not any("#REF" in c for c in cells)
    assert any(c == "=AVERAGE(F3:F4)" for c in cells)


def test_load_demo_case_copies_state_and_refuses_to_overwrite(tmp_path, monkeypatch):
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location("ldc", pathlib.Path("scripts/load_demo_case.py")); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    monkeypatch.setattr(m, "ROOT", tmp_path)
    src = tmp_path / "src"; src.mkdir(); (src / "state.json").write_text("{}")
    assert m.main(["--from", str(src)]) == 0 and (tmp_path / "data/cases/demo/state.json").exists()
    assert m.main(["--from", str(src)]) == 1 and m.main(["--from", str(src), "--force"]) == 0
    assert m.main(["--from", str(tmp_path / "none")]) == 2


def _fld(n, v, doc="d1", page=1):
    from app.core.models import ExtractedField, ValidationStatus as V
    return ExtractedField(name=n, value=None if v is None else D(v), status=V.VERIFIED if v is not None else V.MISSING, doc_id=doc, page=page, confidence=0.8)


def test_derived_fields_use_cited_inputs_and_never_overwrite(tmp_path):
    from app.pipeline import Case
    from app.calc.anchor import Allocation
    c = Case("t", "mainboard", tmp_path / "c")
    c.fields = [_fld("qib_portion_excl_anchor_shares", "2432009", "ms2", 2), _fld("anchor_shares", "3648013", "al1", 1), _fld("qib_portion_shares", None),
                _fld("offer_for_sale_shares", "12174046", "rhp", 111), _fld("employee_reservation_shares", "14000", "rhp", 111),
                _fld("nii_portion_shares", "1824007", "ms2", 2), _fld("retail_portion_shares", "4256017", "ms2", 2), _fld("net_offer_shares", None),
                _fld("anchor_investors", None), _fld("anchor_alloc_aif_shares", None), _fld("anchor_alloc_nbfc_shares", None)]
    c.anchor_allocs = [Allocation("A FUND", "other", D(10), D(7000)), Allocation("B ALTERNATIVE INVESTMENT FUND", "other", D(5), D(3500))]
    c.anchor_source, c.anchor_first_page = "al1", 3
    c._derive_fields()
    F = {f.name: f for f in c.fields}
    assert F["qib_portion_shares"].value == D(6080022) and "DERIVED (CALC)" in F["qib_portion_shares"].excerpt and "al1 p1" in F["qib_portion_shares"].excerpt
    assert F["net_offer_shares"].value == D(12160046) and "equal" in F["net_offer_shares"].excerpt       # = QIB + NII + retail
    assert F["anchor_investors"].value == D(2) and F["anchor_investors"].page == 3
    assert F["anchor_alloc_aif_shares"].value == D(5)                                                   # only a name that states the category
    assert F["anchor_alloc_nbfc_shares"].value is None and "nothing is assumed" in F["anchor_alloc_nbfc_shares"].excerpt


def test_employee_discount_is_read_from_the_nse_pages():
    import re
    from app.extract.extractor import load_fields
    from app.extract.multidoc import expand
    spec = next(s for s in load_fields() if s["name"] == "employee_discount_per_share")
    pats = spec["sources"]["market_snapshot"]
    for text in ("Discount Rs. 65 per equity share to Eligible Employees", "Discount Rs. 65 per Equity Share offered to Eligible Employees"):
        assert any((m := re.search(expand(p), text, re.I)) and m.group(1) == "65" for p in pats)
