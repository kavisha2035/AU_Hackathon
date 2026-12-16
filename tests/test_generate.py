from decimal import Decimal as D
import pytest
from openpyxl import load_workbook
from app.calc.financials import standard_pack
from app.core.models import ExtractedField, ValidationStatus as V, ComplianceTest, CheckStatus as S
from app.generate import narrative as nv
from app.generate.ic_note import build_note, completeness, write_docx, write_pdf


class LLM:
    def __init__(self, t): self.t = t
    def draft(self, title, ph, context=None, feedback=None): return self.t


def F(n, v, unit="INR", page=1):
    return ExtractedField(name=n, value=v, unit=unit, doc_id="rhp-001", page=page, status=V.VERIFIED, confidence=.97)


def test_number_guard_on_narrative():
    rec = {"post_issue_mcap": "3,723 INR cr"}
    assert nv.render("Mcap is {post_issue_mcap} in FY26.", rec).startswith("Mcap is 3,723")
    with pytest.raises(nv.NumberGuardError):
        nv.render("Revenue grew 45% to {post_issue_mcap}", rec)
    assert nv.draft_section(LLM("Grew 45%"), "x", [], rec) is None
    assert nv.draft_section(LLM("uses {unknown}"), "x", [], rec) is None


def test_ic_note(tmp_path):
    fields = [F("price_band_upper", D(700)), F("post_issue_shares", D(57282100), "shares", 7)]
    metrics = standard_pack({"revenue": D(200), "pat": D(30)}, "FY26")
    tests = [ComplianceTest(rule_id="STOP_LOSS", clause="c1", threshold="5%", actual="665", status=S.MONITORING)]
    sec = build_note("mainboard", fields, metrics, tests, None, LLM("Upper band {price_band_upper} for FY26."))
    by = {s.key: s for s in sec}
    assert by["executive_summary"].narrative == "Upper band 700 INR for FY26."
    assert any(i.text == "price_band_lower: N/A" for i in by["executive_summary"].items)   # N/A, no break
    assert "[To be completed by reviewer]" in by["recommendation"].items[0].text
    assert any("STOP_LOSS" in i.text and "MONITORING" in i.text for i in by["compliance_status"].items)
    assert 0 < completeness(sec) <= 100
    write_docx(sec, tmp_path / "n.docx"); write_pdf(sec, tmp_path / "n.pdf")
    assert (tmp_path / "n.docx").stat().st_size > 0 and (tmp_path / "n.pdf").stat().st_size > 0
    sme = build_note("sme", fields, metrics, [ComplianceTest(rule_id="MIN_MCAP", clause="", threshold="", actual="1", status=S.FAIL)], None, None)
    assert any("N/A for this IPO type" in i.text for i in {s.key: s for s in sme}["compliance_status"].items)


def test_working_formulas(tmp_path):
    from app.generate.working import write_working
    fin = {"revenue": D(200), "pat": D(30), "net_worth": D(300), "shares": D(10), "price": D(100), "prev_revenue": D(100)}
    p = tmp_path / "w.xlsx"
    cells = write_working(p, [F("x", D(1))], fin, [("A", D(4)), ("B", None)],
                          {"industry_group": (D(45), D(50))}, [], None, [])
    wb = load_workbook(p)
    assert wb.sheetnames == ["Extracted", "Financials", "Scenarios", "Policy", "Anchor", "Interim", "Peers", "Exceptions", "Sources", "Documents"]
    f = wb["Financials"][cells["pat_margin"].split("!")[1]].value
    assert f.startswith("=") and "/" in f and "$B$" in f             # live formula over input cells, not a pasted number
    assert "division by zero" in f and "negative denominator" in f and "input missing" in f
    s = wb["Scenarios"]
    assert s["D3"].value.startswith("=IF(") and wb["Financials"]["B2"].value == 200.0
