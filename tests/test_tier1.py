"""Final-fix tests: metric definitions, allotment-based limits, reviewer inputs."""
from decimal import Decimal as D

from app.calc.financials import standard_pack
from app.core.models import CheckStatus as S
from app.policy import engine as pe
from app.policy.runner import Scenario, shares_for

V = {"revenue": D(3626), "pat": D("508.8"), "total_income": D(3700), "ronw_pct": D("9.75"), "shares": D("57.2821"),
     "price": D(700), "price_lo": D(665), "net_worth": D("5531.59"), "prev_net_worth": D("4901.38")}


def test_metric_definitions():
    m = {x.metric: x for x in standard_pack(V, "FY26")}
    assert m["pat_margin"].result == D("508.8") / D(3700)                       # PAT / total income
    assert m["roe"].result == D("508.8") / ((D("5531.59") + D("4901.38")) / 2) and "average" in m["roe"].formula   # unrounded
    assert m["mcap_to_sales"].result == D(700) * D("57.2821") / D(3626)
    assert m["pe_lower_band"].result == D(665) * D("57.2821") / D("508.8")
    assert standard_pack({**V, "total_income": None}, "FY26")[1].result is None  # missing stays missing


def test_shares_for_floor_to_lot():
    mx, al = shares_for(Scenario("A", D(250_000_000), D(25)), D(700), D(21))
    assert mx == D(357_126) and mx % 21 == 0                                      # floor(2.5e8/700/21)*21
    assert al == D(14_280) and al % 21 == 0                                       # floor(357126/25/21)*21
    assert shares_for(Scenario("B", D(1), None), D(700), D(21)) == (D(0), None)   # no multiple: no allotment assumed
    assert shares_for(Scenario("C", None, D(25)), D(700), D(21)) == (None, None)


def test_bank_holding_uses_allotment_and_free_float_uses_ofs():
    assert pe.bank_holding(None, D(57282100), "A").status == S.MANUAL_REVIEW
    t = pe.bank_holding(D(572_821), D(57282100), "A")
    assert t.status == S.FAIL and pe.bank_holding(D(14_280), D(57282100), "A").status == S.PASS
    ff = pe.free_float(D(12174046), D(57282100))
    assert ff.status == S.PASS and "sample IC note" in ff.note and ff.actual.startswith("21.25")


def test_profitability_two_years_only_when_tech_led():
    pats = [D(-5), D(2), D(3)]
    assert pe.profitability(pats).status == S.FAIL
    t = pe.profitability(pats, tech_led=True)
    assert t.status == S.PASS and "tech-led" in t.threshold


def test_rbi_attestation_needs_a_reviewer():
    assert pe.rbi_defaulter(None).status == S.MANUAL_REVIEW
    assert pe.rbi_defaulter({"status": "pass", "note": "checked list"}).status == S.PASS
    assert pe.rbi_defaulter({"status": "fail"}).status == S.FAIL


def test_percent_metrics_display_as_percent():
    from app.generate.ic_note import fmt_metric
    m = next(x for x in standard_pack(V, "FY26") if x.metric == "pat_margin")
    assert fmt_metric(m) == "13.75%"


def test_inputs_endpoint_validates_and_hides_bank_figures_from_analysts(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.api import main
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    H = lambda role: {"X-User": "t", "X-Role": role}
    c = TestClient(main.app); assert c.post("/cases?case_id=i1", headers=H("analyst")).status_code == 200
    body = {"tech_led": True, "rbi_defaulter": {"status": "pass", "note": "n"}, "bank": {"net_worth_cr": "20000"}, "days_blocked": 3}
    assert c.put("/cases/i1/inputs", json=body, headers=H("reviewer")).status_code == 200
    assert c.put("/cases/i1/inputs", json={"rbi_defaulter": {"status": "maybe"}}, headers=H("reviewer")).status_code == 400
    assert c.put("/cases/i1/inputs", json={"bank": {"net_worth_cr": "-1"}}, headers=H("reviewer")).status_code == 400
    assert "bank" in c.get("/cases/i1/inputs", headers=H("approver")).json()["inputs"]
    got = c.get("/cases/i1/inputs", headers=H("analyst")).json()["inputs"]
    assert "bank" not in got and got["tech_led"] is True


def test_exception_report_separates_nil_from_missing_groups_by_document_and_flags_unstated_retrieval(tmp_path):
    from datetime import datetime, timezone
    from app.core.models import ExtractedField, ValidationStatus as VS
    from app.ingest.registry import Registry
    from app.validate.report import build_report
    f = tmp_path / "s.pdf"; f.write_bytes(b"%PDF-1.4 x")
    reg = Registry(tmp_path / "r"); reg.register(f, "market_snapshot", "nse")
    flds = [ExtractedField(name="long_term_borrowings_fy26", status=VS.MISSING, excerpt="printed as '-' (nil) on p92, not stored as 0"),
            ExtractedField(name="bid_lot_size", status=VS.MISSING), ExtractedField(name="anchor_price", status=VS.MISSING)]
    rows = build_report(flds, [], reg, [], [], now=datetime(2026, 10, 17, tzinfo=timezone.utc))
    cats = {r["item"]: r for r in rows}
    assert cats["long_term_borrowings_fy26"]["category"] == "nil_in_source" and cats["bid_lot_size"]["category"] == "missing_field"
    assert "needs:" in cats["bid_lot_size"]["detail"] and "market_snapshot" in cats["bid_lot_size"]["detail"]
    assert any(r["category"] == "stale_market_data" and "not stated" in r["detail"] for r in rows)


def test_as_of_date_drives_staleness_and_a_cited_correction_clears_the_gap(tmp_path, monkeypatch):
    import fitz
    from fastapi.testclient import TestClient
    from app.api import main
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    H = lambda role: {"X-User": "t", "X-Role": role}
    f = tmp_path / "rhp.pdf"; d = fitz.open()
    for t in ("Basic Terms of the Offer", "Capital Structure"):
        d.new_page().insert_text((72, 72), t + " Public shareholding post issue 85.44 " + "x" * 80)
    d.set_toc([[1, "Basic Terms of the Offer", 1], [1, "Capital Structure", 2]]); d.save(str(f))
    c = TestClient(main.app); c.post("/cases?case_id=a1", headers=H("analyst"))
    c.post("/cases/a1/documents", data={"doc_type": "rhp", "source_owner": "i"}, files={"file": ("rhp.pdf", f.read_bytes())}, headers=H("analyst"))
    c.post("/cases/a1/extract", headers=H("analyst"))
    ex = lambda: c.get("/cases/a1/exceptions", headers=H("reviewer")).json()
    assert any(r["item"] == "public_shareholding_post_issue" for r in ex())
    r = c.post("/cases/a1/fields/public_shareholding_post_issue/correct", json=dict(value="85.44", reason="RHP capital structure", doc_id="rhp-001", page=1), headers=H("reviewer"))
    assert r.status_code == 200
    assert not any(r["item"] == "public_shareholding_post_issue" and r["category"] == "missing_field" for r in ex())
    assert main.CASES["a1"].as_of().date().isoformat() == "2026-10-17"
    assert c.put("/cases/a1/inputs", json={"as_of_date": "2026-10-20"}, headers=H("reviewer")).status_code == 200
    assert main.CASES["a1"].as_of().date().isoformat() == "2026-10-20"
