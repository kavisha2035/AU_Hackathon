"""Calculation lineage (input -> extracted field -> document/page), period-length comparability, and immutable
versions across regenerations (drafts and approved versions preserved, diff and audit working across them)."""
import tempfile
from decimal import Decimal as D
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.api import main
from app.audit.review import ReviewError, ReviewSession
from app.calc.periods import label_months, stub_months
from app.calc.provenance import INPUT_SOURCES, input_months
from app.core.models import ExtractedField, Role, ValidationStatus as V
from app.extract.text_rows import find_in_text_rows
from app.ingest.parse import ParsedPage
from app.pipeline import Case


def F(name, v, st=V.VERIFIED, doc="rhp-001", page=3, months=12, **kw):
    per = name[-4:].upper() if "_fy" in name else None
    return ExtractedField(name=name, value=None if v is None else D(str(v)), unit="x", doc_id=doc, page=page, status=st,
                          confidence=0.9, period=per, period_months=months if per else None,
                          period_basis="header" if per else None, **kw)


def full(**over):
    base = [F("revenue_from_operations_fy26", "2000", page=11), F("revenue_from_operations_fy25", "1600", page=11),
            F("ebitda_fy26", "500", page=12), F("restated_pat_fy26", "300", page=10), F("restated_pat_fy25", "250", page=10),
            F("net_worth_fy26", "1500", page=13), F("net_worth_fy25", "1000", page=13), F("total_income_fy26", "2000", page=11), F("return_on_net_worth_pct_fy26", "20", page=13),
            F("price_band_lower", "90", page=1, doc="pb-001"), F("long_term_borrowings_fy26", "100", page=14),
            F("short_term_borrowings_fy26", "50", page=14), F("cash_and_bank_balances_fy26", "80", page=15),
            F("depreciation_and_amortisation_fy26", "70", page=10), F("total_equity_fy26", "1500", page=12),
            F("intangible_assets_fy26", "100", page=12), F("capital_work_in_progress_fy26", "50", page=12),
            F("deferred_tax_liabilities_net_fy26", "20", page=12),
            F("post_issue_shares", "50000000", page=5, doc="rhp-002"), F("price_band_upper", "100", page=1, doc="pb-001")]
    d = {f.name: f for f in base}
    for k, v in over.items():
        if v is None: d.pop(k, None)
        else: d[k] = v
    return list(d.values())


def case_with(fields):
    c = Case("lv", "mainboard", Path(tempfile.mkdtemp()))
    c.fields = fields; c.session = ReviewSession("lv", fields, 1)
    return c


def by(ms): return {m.metric: m for m in ms}


# ---- 1. inputs mapped to extracted fields --------------------------------------------------------
def test_every_requested_input_is_mapped_to_an_extracted_field():
    for k in ("revenue", "net_worth", "total_debt", "cash", "ebit", "capital_employed"):
        assert INPUT_SOURCES[k], k
    c = case_with(full())
    v = c.fin_inputs()
    assert v["revenue"] == D(2000) and v["prev_revenue"] == D(1600) and v["net_worth"] == D(1500) and v["cash"] == D(80)
    assert v["total_debt"] == D(150)                       # long-term + short-term borrowings
    assert v["ebit"] == D(430)                             # RHP definition: EBITDA - depreciation and amortisation
    assert v["capital_employed"] == D(1520)                # RHP definition: equity - intangibles - CWIP + borrowings + deferred tax
    assert v["shares"] == D(50) and v["price"] == D(100)   # shares in millions


def test_chained_calculations_use_mapped_inputs():
    m = by(case_with(full()).metrics())
    assert m["pat_margin"].result == D(300) / D(2000) and m["ebitda_margin"].result == D(500) / D(2000)
    assert m["revenue_growth"].result == (D(2000) - D(1600)) / D(1600)
    assert m["debt_to_equity"].result == D(150) / D(1500) and m["roe"].result == D(300) / D(1250)                  # PAT / average(1500, 1000), unrounded
    mcap = D(100) * D(50)                                   # 5000 INR mn
    assert m["pe"].result == mcap / D(300) and m["price_to_book"].result == mcap / D(1500)
    ev = mcap + D(150) - D(80)                              # mcap -> ev -> ev multiples (two-step chain)
    assert m["ev_to_ebitda"].result == ev / D(500) and m["ev_to_sales"].result == ev / D(2000)
    assert all(x.status == "verified" for x in m.values() if x.result is not None)
    assert m["roce"].result == D(430) / D(1520) and m["roce"].status == "verified"


def test_a_missing_part_of_a_sum_blocks_the_calculation_and_names_it():
    c = case_with(full(short_term_borrowings_fy26=None))
    assert c.fin_inputs()["total_debt"] is None             # a partial debt figure would understate leverage
    m = by(c.metrics())
    for n in ("debt_to_equity", "ev_to_ebitda", "ev_to_sales"):
        assert m[n].result is None and m[n].status == "not_calculated" and "short_term_borrowings_fy26" in m[n].status_reason


def test_unverified_input_taints_dependent_chain_and_names_the_field():
    c = case_with(full(long_term_borrowings_fy26=F("long_term_borrowings_fy26", "100", V.LOW_CONFIDENCE)))
    m = by(c.metrics())
    assert m["debt_to_equity"].status == "unverified" and "long_term_borrowings_fy26" in m["debt_to_equity"].status_reason
    assert m["ev_to_ebitda"].status == "unverified" and "via ev" in m["ev_to_ebitda"].status_reason
    assert m["pe"].status == "verified" and m["roe"].status == "verified"       # independent chains stay clean
    assert m["debt_to_equity"].result == D(150) / D(1500)                       # status never changes a number


# ---- 2. provenance: document and page of every input --------------------------------------------
def test_every_calculation_input_records_document_and_page():
    ms = by(case_with(full()).metrics())
    lin = ms["ev_to_ebitda"].lineage                         # chain: price, shares -> mcap -> ev (+debt, cash) / ebitda
    assert set(lin) == {"price", "shares", "total_debt", "cash", "ebitda"}
    assert lin["price"]["fields"] == [dict(field="price_band_upper", sign=1, doc_id="pb-001", page=1, period=None,
                                           period_months=None, period_basis=None, status="verified")]
    assert lin["shares"]["fields"][0]["doc_id"] == "rhp-002" and lin["shares"]["fields"][0]["page"] == 5
    debt = {f["field"]: (f["doc_id"], f["page"]) for f in lin["total_debt"]["fields"]}
    assert debt == {"long_term_borrowings_fy26": ("rhp-001", 14), "short_term_borrowings_fy26": ("rhp-001", 14)}
    assert lin["cash"]["fields"][0]["page"] == 15 and lin["ebitda"]["fields"][0]["page"] == 12
    for name, m in ms.items():
        for key, info in m.lineage.items():
            if m.result is not None:                       # a calculated number must trace every input to a document and page
                assert info["fields"] and all(f["doc_id"] and f["page"] for f in info["fields"]), (name, key)


def test_reviewer_correction_with_citation_becomes_the_recorded_source():
    c = case_with(full(net_worth_fy26=F("net_worth_fy26", None, V.MISSING, doc=None, page=None)))
    c.session.correct("net_worth_fy26", D(1400), "rev", Role.REVIEWER, "from audited BS",
                      citation=dict(doc_id="fs-009", page=77, verified=True))
    m = by(c.metrics())["price_to_book"]
    assert m.result == D(100) * D(50) / D(1400) and m.status == "verified"
    f = m.lineage["net_worth"]["fields"][0]
    assert (f["doc_id"], f["page"]) == ("fs-009", 77)


def test_missing_input_lineage_still_lists_the_field_that_should_supply_it():
    m = by(case_with(full(cash_and_bank_balances_fy26=None)).metrics())["ev_to_sales"]
    f = m.lineage["cash"]["fields"][0]
    assert m.lineage["cash"]["status"] == "missing" and f["field"] == "cash_and_bank_balances_fy26" and f["doc_id"] is None


def test_excel_shows_sources_and_lineage_sheet(tmp_path):
    from app.generate.working import write_working
    c = case_with(full()); mets = c.metrics(); p = tmp_path / "w.xlsx"
    write_working(p, c.fields, c.fin_inputs(), [], {}, [], None, [], trust=c._trust_view(mets))
    wb = load_workbook(p)
    rows = {r[0].value: r for r in wb["Financials"].iter_rows(min_row=2) if r[0].value}
    assert rows["total_debt"][5].value == "rhp-001" and rows["total_debt"][6].value == "p14" and rows["total_debt"][7].value == 12
    assert rows["price"][5].value == "pb-001"
    lin = [tuple(c.value for c in r) for r in wb["Lineage"].iter_rows(min_row=2)]
    assert ("ev_to_ebitda", "cash", "VERIFIED", "cash_and_bank_balances_fy26", "rhp-001", 15, "FY26", 12) in lin


# ---- 3. actual period lengths -------------------------------------------------------------------
@pytest.mark.parametrize("label,months", [("For the period ended June 30,", 3), ("for the six months ended September 30", 6),
                                          ("period ended December 31,", 9), ("Nine months ended", 9),
                                          ("For the year ended March 31,", 12), ("Particulars", None)])
def test_stub_months_from_header_text(label, months):
    assert stub_months(label) == months


@pytest.mark.parametrize("label,months", [("FY26", 12), ("FY2026", 12), ("9MFY26", 9), ("H1FY26", 6), ("Q1FY27", 3), ("STUB", None), (None, None)])
def test_label_months(label, months):
    assert label_months(label) == months


def test_text_row_extraction_reads_period_length_from_the_column_header():
    text = "\n".join(["Particulars", "For the period ended June 30,", "2026", "For the year ended March 31,", "2026", "2025", "2024",
                      "Revenue from operations", "360.08", "3,626.48", "4,690.80", "4,281.89"])
    pg = [ParsedPage(1, text, "text")]
    fy = find_in_text_rows(pg, ["Revenue from operations"], "FY26")[0]
    stub = find_in_text_rows(pg, ["Revenue from operations"], "STUB")[0]
    assert fy["value"] == D("3626.48") and fy["period_months"] == 12
    assert stub["value"] == D("360.08") and stub["period_months"] == 3


def test_extracted_field_carries_the_period_length(tmp_path):
    from app.extract.extractor import extract_field
    from app.extract.section_index import Section
    text = "\n".join(["Summary", "For the year ended March 31,", "2026", "2025", "Revenue from operations", "2,000.00", "1,600.00"])
    spec = dict(name="revenue_from_operations_fy26", unit="INR_mn", period="FY26", rhp_section=["Summary"],
                aliases=["Revenue from operations"], type="number", tables=False)
    f = extract_field(spec, "rhp", {1: ParsedPage(1, "Amounts in INR million\n" + text, "text")},
                      [Section("Summary", 1, 1)], None, False)
    assert f.value == D("2000.00") and f.period_months == 12 and f.period_basis == "header"


def test_growth_withheld_when_period_lengths_differ():
    c = case_with(full(restated_pat_fy26=F("restated_pat_fy26", "300", months=9)))       # 9M current vs 12M previous
    assert input_months(c.input_trust())["pat"] == 9
    m = by(c.metrics())
    assert m["pat_growth"].result is None and "non-comparable periods (9M vs 12M)" in m["pat_growth"].status_reason
    assert m["revenue_growth"].result is not None                                            # revenue periods match
    assert m["pat_margin"].result is None and "non-comparable" in m["pat_margin"].exception   # 9M pat / 12M total income
    for n in ("pe", "eps"):                                                           # annual ratios need 12M
        assert m[n].result is None and "not a full-year period (pat 9M)" in m[n].exception, n
    assert m["ebitda_margin"].result is not None and m["debt_to_equity"].result is not None   # unaffected


def test_unknown_period_length_is_not_assumed_comparable():
    f = F("restated_pat_fy26", "300"); f.period = None; f.period_months = None; f.period_basis = None   # nothing to read it from
    m = by(case_with(full(restated_pat_fy26=f)).metrics())
    assert m["pat_growth"].result is None and "period length unknown" in m["pat_growth"].exception
    assert m["pe"].result is None and "period length unknown" in m["pe"].exception


def test_old_extractions_fall_back_to_the_fy_label():
    f = F("restated_pat_fy26", "300"); f.period_months = None; f.period_basis = None       # saved before period_months existed
    m = by(case_with(full(restated_pat_fy26=f)).metrics())
    assert m["pat_growth"].result == (D(300) - D(250)) / D(250)
    assert input_months(case_with(full(restated_pat_fy26=f)).input_trust())["pat"] == 12


def test_excel_flags_the_same_period_refusal(tmp_path):
    from app.generate.working import write_working
    c = case_with(full(restated_pat_fy26=F("restated_pat_fy26", "300", months=9)))
    mets = c.metrics(); p = tmp_path / "w.xlsx"
    write_working(p, c.fields, c.fin_inputs(), [], {}, [], None, [], trust=c._trust_view(mets))
    rows = {r[0].value: r for r in load_workbook(p)["Financials"].iter_rows(min_row=2) if r[0].value}
    assert "non-comparable periods (9M vs 12M)" in rows["pat_growth"][1].value
    assert str(rows["revenue_growth"][1].value).startswith("=IF(OR(")                       # comparable: live formula as before


# ---- 4-6. immutable versions across regenerations ------------------------------------------------
def gen_case():
    return case_with(full())


def test_every_regeneration_creates_a_new_immutable_version(tmp_path):
    c = Case("lv", "mainboard", tmp_path / "c"); c.fields = full(); c.session = ReviewSession("lv", c.fields, 1)
    c.generate("ann")
    v1 = {n: p.read_bytes() for n, p in c.outputs.items()}; h1 = c.session.snapshot_meta[1]["sha256"]
    assert c.session.version == 1 and (c.root / "v1" / "IPO_Working.xlsx").exists()
    c.inputs["days_blocked"] = c.inputs.get("days_blocked", 0) + 1; c.generate("ann")
    assert c.session.version == 2 and (c.root / "v2" / "IPO_Working.xlsx").exists()
    assert set(c.version_outputs) == {1, 2} and c.version_outputs[1]["IC_Note.docx"].parent.name == "v1"
    assert {n: p.read_bytes() for n, p in c.version_outputs[1].items()} == v1       # v1 files byte-identical after v2
    assert all(p.exists() for p in c.version_outputs[1].values())
    assert c.session.snapshot_meta[1]["sha256"] == h1 and c.session.verify_snapshots() == []
    c.inputs["days_blocked"] = c.inputs.get("days_blocked", 0) + 1; c.generate("ann")
    assert c.session.version == 3 and sorted(c.session.snapshots) == [1, 2, 3]
    assert [h["state"] for h in c.session.history()] == ["superseded_draft", "superseded_draft", "draft"]
    assert [e.version for e in c.session.events if e.action == "new_version_opened"] == [2, 3]


def test_frozen_version_cannot_be_rewritten_and_tampering_is_detected():
    c = gen_case(); c.session.regenerate("a")
    with pytest.raises(ReviewError, match="frozen"):
        c.session._freeze("a", Role.APPROVER)
    c.session.snapshots[1]["post_issue_shares"]["value"] = "1"                              # someone edits the stored snapshot
    assert c.session.verify_snapshots() == [1]


def test_approved_version_survives_regeneration_as_a_new_draft(tmp_path):
    c = Case("lv", "mainboard", tmp_path / "c"); c.fields = full(); c.session = ReviewSession("lv", c.fields, 1)
    c.generate("ann"); c.session.approve("boss", Role.APPROVER, [])
    assert c.session.status == "approved" and c.session.approvals[1]["by"] == "boss"
    c.inputs["days_blocked"] = c.inputs.get("days_blocked", 0) + 1; c.generate("ann")
    s = c.session
    assert s.version == 2 and s.status == "draft"                                          # new draft, not silently approved
    assert s.approvals == {1: s.approvals[1]} and s.approvals[1]["signed_by"] == ["boss"]  # v1 approval untouched
    assert [h["state"] for h in s.history()] == ["approved", "draft"]
    assert all(p.exists() for p in c.version_outputs[1].values())
    s.approve("boss", Role.APPROVER, [])
    assert [h["state"] for h in s.history()] == ["approved", "approved"] and sorted(s.approvals) == [1, 2]


def test_draft_edited_after_generation_goes_to_a_new_version_and_old_draft_is_kept(tmp_path):
    c = Case("lv", "mainboard", tmp_path / "c"); c.fields = full(); c.session = ReviewSession("lv", c.fields, 1)
    c.generate("ann")
    c.session.correct("net_worth_fy26", D(1400), "rev", Role.REVIEWER, "restated", citation=dict(doc_id="fs-1", page=2, verified=True))
    assert c.session.version == 2                                                            # v1 draft untouched
    assert c.session.snapshots[1]["net_worth_fy26"]["value"] == "1500"
    c.generate("ann")                                                                        # freezes v2 (no extra bump)
    assert c.session.version == 2 and c.session.snapshots[2]["net_worth_fy26"]["value"] == "1400"


def test_diff_works_across_regenerations_including_metrics(tmp_path):
    c = Case("lv", "mainboard", tmp_path / "c"); c.fields = full(); c.session = ReviewSession("lv", c.fields, 1)
    c.generate("ann")
    c.session.correct("net_worth_fy26", D(1400), "rev", Role.REVIEWER, "restated", citation=dict(doc_id="fs-1", page=2, verified=True))
    c.generate("ann")
    c.inputs["days_blocked"] = c.inputs.get("days_blocked", 0) + 1; c.generate("ann")                                                                        # v3: identical to v2
    d12 = {r["field"]: r for r in c.session.diff(1, 2)}
    assert d12["net_worth_fy26"]["before"] == "1500" and d12["net_worth_fy26"]["after"] == "1400"
    assert "metric:price_to_book" in d12 and "metric:debt_to_equity" in d12 and "metric:pe" not in d12
    assert d12["metric:price_to_book"]["status_before"] == "verified"
    assert c.session.diff(2, 3) == []                                                       # a pure regeneration changes nothing
    assert {r["field"] for r in c.session.diff(1, 3)} == set(d12)
    with pytest.raises(KeyError):
        c.session.diff(1, 9)


def test_audit_history_spans_regenerations_with_version_and_source_at_event_time(tmp_path):
    c = Case("lv", "mainboard", tmp_path / "c"); c.fields = full(); c.session = ReviewSession("lv", c.fields, 1)
    c.generate("ann")
    c.session.correct("net_worth_fy26", D(1400), "rev", Role.REVIEWER, "restated", citation=dict(doc_id="fs-1", page=2, verified=True))
    c.generate("ann"); c.inputs["days_blocked"] = 1; c.generate("ann")
    rows = c.session.audit_rows(Role.APPROVER)
    assert sorted({r["version"] for r in rows}) == [1, 2, 3]
    assert [r["version"] for r in rows if r["action"] == "regenerate"] == [1, 2, 3]
    corr = next(r for r in rows if r["action"] == "correct")
    assert (corr["source_file"], corr["page_section"]) == ("fs-1", 2) and corr["version"] == 2
    assert [r["action"] for r in c.session.audit_rows(Role.APPROVER, version=1)] == ["policy_run", "regenerate"]
    import csv
    for v in (1, 2, 3):                                                                      # each version's own audit export is kept
        text = (c.root / f"v{v}" / "Audit_Log.csv").read_text(encoding="utf-8")
        assert f"outputs regenerated as v{v}" in text
    assert "correct" not in (c.root / "v1" / "Audit_Log.csv").read_text(encoding="utf-8")   # v1's log predates the correction


def test_approve_requires_regeneration_if_values_changed_without_a_version_bump():
    c = gen_case(); c.session.regenerate("a")
    c.session.overlay["net_worth_fy26"] = dict(value=D(1), reason="x", reviewer="r", citation=None, ts="t", version=1)   # bypasses correct()
    assert c.session.is_stale()
    with pytest.raises(ReviewError, match="regenerate outputs"):
        c.session.approve("boss", Role.APPROVER, [])


def test_state_round_trips_with_version_history(tmp_path):
    from app import store
    c = Case("lv", "mainboard", tmp_path / "c"); c.fields = full(); c.session = ReviewSession("lv", c.fields, 1)
    c.generate("ann"); c.inputs["days_blocked"] = 1; c.generate("ann"); store.save_case(c)
    d = store.load_case(c.root)
    assert sorted(d.session.snapshots) == [1, 2] and d.session.verify_snapshots() == [] and sorted(d.version_outputs) == [1, 2]
    d.inputs["days_blocked"] = 9; d.generate("ann")
    assert d.session.version == 3 and (d.root / "v1" / "IPO_Working.xlsx").exists()


def test_api_versions_history_diff_and_versioned_downloads(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    H = {"X-User": "t", "X-Role": "reviewer"}
    cl = TestClient(main.app)
    assert cl.post("/cases?case_id=vv", headers=H).status_code == 200
    c = main.CASES["vv"]; c.fields = full(); c.session = ReviewSession("vv", c.fields, 1)
    assert cl.post("/cases/vv/generate", headers=H).json()["version"] == 1
    assert cl.post("/cases/vv/generate", headers=H).json()["version"] == 1       # nothing changed: no new version
    main.CASES["vv"].inputs["days_blocked"] = 3
    assert cl.post("/cases/vv/generate", headers=H).json()["version"] == 2
    v = cl.get("/cases/vv/versions", headers=H).json()
    assert v["current"] == 2 and v["snapshots"] == [1, 2] and [h["version"] for h in v["history"]] == [1, 2]
    assert v["outputs"]["1"] and v["tampered"] == []
    assert cl.get("/cases/vv/diff?a=1&b=2", headers=H).json() == []
    assert cl.get("/cases/vv/outputs/IPO_Working.xlsx?version=1", headers=H).status_code == 200
    assert cl.get("/cases/vv/outputs/IPO_Working.xlsx?version=7", headers=H).status_code == 404
    rows = cl.get("/cases/vv/audit?version=1", headers={"X-User": "t", "X-Role": "approver"}).json()
    assert rows and {r["version"] for r in rows} == {1}


def test_signed_parts_and_missing_part_of_capital_employed():
    c = case_with(full(intangible_assets_fy26=None))
    assert c.fin_inputs()["capital_employed"] is None                       # a missing deduction is never treated as 0
    m = by(c.metrics())["roce"]
    assert m.result is None and "intangible_assets_fy26" in m.status_reason
    lin = by(case_with(full()).metrics())["roce"].lineage["capital_employed"]["fields"]
    assert {f["field"]: f["sign"] for f in lin}["intangible_assets_fy26"] == -1
