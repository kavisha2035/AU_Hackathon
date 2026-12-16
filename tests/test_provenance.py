"""Source-status propagation: verified / unverified / missing / chained calculations, Excel and IC note display."""
from decimal import Decimal as D

import pytest

from app.audit.review import ReviewSession
from app.calc.financials import standard_pack
from app.calc.provenance import annotate, field_trust, input_trust, node_status
from app.core.models import ExtractedField, ValidationStatus as V
from app.generate.ic_note import build_note
from app.generate.working import write_working
from app.pipeline import Case

FIELDS = dict(pat="restated_pat_fy26", prev_pat="restated_pat_fy25", shares="post_issue_shares", price="price_band_upper")


def F(name, v, st=V.VERIFIED, **kw):
    kw.setdefault("period", name[-4:].upper() if "_fy" in name else None)
    return ExtractedField(name=name, value=None if v is None else D(str(v)), unit="x", doc_id="rhp-001", page=3, status=st,
                          confidence=kw.pop("confidence", 0.9), **kw)


def good(**over):
    base = {"restated_pat_fy26": F("restated_pat_fy26", "508.80"), "restated_pat_fy25": F("restated_pat_fy25", "727.57"),
            "post_issue_shares": F("post_issue_shares", "57282100"), "price_band_upper": F("price_band_upper", "450")}
    base.update(over)
    return list(base.values())


def case_with(fields, accepted=()):
    c = Case("p", "mainboard", __import__("pathlib").Path(__import__("tempfile").mkdtemp()))
    c.fields = fields; c.session = ReviewSession("p", fields, 1)
    for n in accepted: c.session.accepted[n] = "rev"
    return c


def by(ms): return {m.metric: m for m in ms}


def test_all_inputs_verified_gives_verified_results_with_unchanged_numbers():
    c = case_with(good()); ms = by(c.metrics())
    raw = by(standard_pack(c.fin_inputs(), "FY26"))
    for n in ("eps", "pe", "pat_growth"):
        assert ms[n].status == "verified" and ms[n].status_reason is None and ms[n].unverified_inputs == []
        assert ms[n].result == raw[n].result                           # status never changes a number
    assert ms["eps"].result == D("508.80") / (D("57282100") / D(1_000_000))


def test_low_confidence_input_marks_result_unverified_and_names_the_input():
    c = case_with(good(restated_pat_fy26=F("restated_pat_fy26", "508.80", V.LOW_CONFIDENCE)))
    ms = by(c.metrics()); raw = by(standard_pack(c.fin_inputs(), "FY26"))
    eps = ms["eps"]
    assert eps.status == "unverified" and eps.result == raw["eps"].result and eps.result is not None
    assert "pat <- restated_pat_fy26 (low confidence)" in eps.status_reason
    assert eps.unverified_inputs == ["pat <- restated_pat_fy26 (low confidence)"]
    assert ms["pat_growth"].status == "unverified"                     # uses pat too
    assert "prev_pat" not in ms["pat_growth"].status_reason            # the verified input is not blamed


def test_chain_pat_to_eps_to_pe():
    c = case_with(good(restated_pat_fy26=F("restated_pat_fy26", "508.80", V.LOW_CONFIDENCE)))
    ms = by(c.metrics())
    assert ms["eps"].status == "unverified" and ms["pe"].status == "unverified"
    assert "pat <- restated_pat_fy26" in ms["pe"].status_reason and "via eps" in ms["pe"].status_reason
    assert ms["pe"].result == by(standard_pack(c.fin_inputs(), "FY26"))["pe"].result


def test_unverified_shares_propagate_through_eps_and_mcap_chains():
    c = case_with(good(post_issue_shares=F("post_issue_shares", "57282100", V.LOW_CONFIDENCE)))
    ms = by(c.metrics())
    assert ms["eps"].status == "unverified" and ms["pe"].status == "unverified" and ms["price_to_book"].status in ("unverified", "not_calculated")
    assert all("post_issue_shares" in ms[n].status_reason for n in ("eps", "pe"))
    assert ms["pat_growth"].status == "verified"                       # does not depend on shares


def test_missing_input_means_no_calculation_and_names_the_input():
    c = case_with(good(price_band_upper=F("price_band_upper", None, V.MISSING)))
    ms = by(c.metrics())
    pe = ms["pe"]
    assert pe.result is None and pe.status == "not_calculated"
    assert "price <- price_band_upper" in pe.status_reason and "input missing" in pe.status_reason
    assert ms["eps"].status == "verified"                              # EPS does not need the price


def test_missing_beats_unverified_but_still_lists_the_unverified_input():
    c = case_with(good(price_band_upper=F("price_band_upper", None, V.MISSING), post_issue_shares=F("post_issue_shares", "57282100", V.LOW_CONFIDENCE)))
    pe = by(c.metrics())["pe"]
    assert pe.result is None and pe.status == "not_calculated"
    assert any("post_issue_shares" in u for u in pe.unverified_inputs) and "price <- price_band_upper" in pe.status_reason


def test_inputs_with_no_mapped_field_are_reported_missing_with_a_reason():
    ms = by(case_with(good()).metrics())
    m = ms["debt_to_equity"]                                            # net_worth is mapped, but its field was not extracted
    assert m.result is None and m.status == "not_calculated" and "net_worth <- net_worth_fy26" in m.status_reason and "field not extracted" in m.status_reason
    r = ms["roce"]                                                      # EBIT and capital employed are built from extracted fields
    assert r.result is None and "ebitda_fy26" in r.status_reason and "total_equity_fy26" in r.status_reason
    from app.calc.provenance import node_status
    assert "no extracted field is mapped" in node_status("roe", {})["reason"]       # an input with no mapping is reported as such


def test_division_by_zero_is_not_calculated_with_that_reason():
    c = case_with(good(restated_pat_fy26=F("restated_pat_fy26", "0")))
    pe = by(c.metrics())["pe"]
    assert pe.result is None and pe.status == "not_calculated" and "zero" in pe.status_reason


def test_reviewer_accept_and_supported_correction_restore_trust_but_unsupported_correction_does_not():
    low = good(restated_pat_fy26=F("restated_pat_fy26", "508.80", V.LOW_CONFIDENCE))
    assert by(case_with(low, accepted=["restated_pat_fy26"]).metrics())["eps"].status == "verified"
    ok = good(restated_pat_fy26=F("restated_pat_fy26", "508.80", V.CORRECTED, confidence=0.9))
    assert by(case_with(ok).metrics())["eps"].status == "verified"
    bad = good(restated_pat_fy26=F("restated_pat_fy26", "508.80", V.CORRECTED, confidence=0.4))
    eps = by(case_with(bad).metrics())["eps"]
    assert eps.status == "unverified" and "without a verified source citation" in eps.status_reason
    assert field_trust(F("restated_pat_fy26", "1", V.CORRECTED, confidence=0.4, citation_ack="rev: ok"))[0] == "verified"


def test_unit_unconfirmed_is_called_out():
    f = F("restated_pat_fy26", "508.80", V.LOW_CONFIDENCE, unit_note="no unit statement found on p3 or the preceding pages; confirm the unit")
    assert "confirm the unit" in field_trust(f)[1]


def test_node_status_direct_api_for_intermediates():
    tr = input_trust(good(post_issue_shares=F("post_issue_shares", "1", V.LOW_CONFIDENCE)))
    assert node_status("post_issue_mcap", tr)["status"] == "unverified"
    assert node_status("ev", tr)["status"] == "not_calculated"          # total_debt / cash unmapped


def test_excel_financials_sheet_shows_status_and_reason_and_formulas_unchanged(tmp_path):
    from openpyxl import load_workbook
    c = case_with(good(restated_pat_fy26=F("restated_pat_fy26", "508.80", V.LOW_CONFIDENCE),
                       price_band_upper=F("price_band_upper", None, V.MISSING)))
    mets = c.metrics(); p = tmp_path / "w.xlsx"
    cells = write_working(p, c.fields, c.fin_inputs(), [], {}, [], None, [], trust=c._trust_view(mets))
    ws = load_workbook(p)["Financials"]
    rows = {r[0].value: r for r in ws.iter_rows(min_row=2) if r[0].value}
    assert rows["pat"][3].value == "UNVERIFIED" and "low confidence" in rows["pat"][4].value and "restated_pat_fy26" in rows["pat"][4].value
    assert rows["price"][3].value == "MISSING" and rows["shares"][3].value == "VERIFIED"
    assert rows["eps"][3].value == "UNVERIFIED" and "pat <- restated_pat_fy26" in rows["eps"][4].value
    assert rows["pe"][3].value == "NOT CALCULATED" and "price <- price_band_upper" in rows["pe"][4].value
    assert rows["post_issue_mcap"][3].value == "NOT CALCULATED"
    assert str(rows["eps"][1].value).startswith("=IF(OR(")              # live formula untouched


def test_excel_numbers_identical_with_and_without_status(tmp_path):
    pytest.importorskip("formulas")
    import formulas
    c = case_with(good(restated_pat_fy26=F("restated_pat_fy26", "508.80", V.LOW_CONFIDENCE)))
    mets = c.metrics()
    a, b = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    ca = write_working(a, c.fields, c.fin_inputs(), [], {}, [], None, [])
    write_working(b, c.fields, c.fin_inputs(), [], {}, [], None, [], trust=c._trust_view(mets))
    def val(p, ref):
        res = formulas.ExcelModel().loads(str(p)).finish().calculate()
        sh, cell = ref.split("!")
        return next(v.value[0][0] for k, v in res.items() if k.upper().endswith(f"{sh.upper()}'!{cell.upper()}"))
    for n in ("eps", "pat_growth"):
        assert val(a, ca[n]) == val(b, ca[n])


def test_ic_note_flags_unverified_calculations_and_keeps_them_out_of_the_narrative():
    c = case_with(good(restated_pat_fy26=F("restated_pat_fy26", "508.80", V.LOW_CONFIDENCE)))
    mets = c.metrics()
    class Spy:
        seen = []
        def draft(self, title, placeholders, context=None, feedback=None):
            Spy.seen.append(list(placeholders)); return "Reviewed."
    sec = {s.key: s for s in build_note("mainboard", c.effective_fields(), mets, [], None, Spy())}
    lines = {i.text.split(":")[0].replace("pe (upper band)", "pe"): i.text for s in sec.values() for i in s.items}
    assert "[UNVERIFIED: pat <- restated_pat_fy26 (low confidence)" in lines["pe"]
    assert "via eps" in lines["pe"]
    assert "UNVERIFIED" not in lines.get("roe", "")                      # roe is N/A (missing), not flagged unverified
    assert "N/A" in lines["roe"] and "input missing" in lines["roe"] and "net_worth" in lines["roe"]
    assert not {p for call in Spy.seen for p in call} & {"pe", "eps"}


def test_ic_note_verified_calculation_has_no_flag():
    c = case_with(good())
    sec = {s.key: s for s in build_note("mainboard", c.effective_fields(), c.metrics(), [], None, None)}
    pe = [i.text for s in sec.values() for i in s.items if i.text.startswith("pe (upper band):")][0]
    assert "UNVERIFIED" not in pe and "[mcap at upper band / pat]" in pe
