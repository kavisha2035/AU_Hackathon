"""The harness must be able to FAIL: each metric is checked against deliberately wrong inputs."""
import json
from decimal import Decimal as D
from pathlib import Path
import fitz
from app.benchmark import metrics as M
from app.benchmark.run import main
from app.calc.financials import standard_pack
from app.core.models import CalculatedMetric, ExtractedField, ValidationStatus as V, CheckStatus as S, ComplianceTest
from app.policy.rating import Rating
from app.policy.runner import Exposure, IPOInputs, Scenario, load_rules, run_all
from app.benchmark.run import unlocked

FIN = {"revenue": D(500), "ebitda": D(120), "pat": D(60), "total_debt": D(40), "net_worth": D(400), "ebit": D(100),
       "capital_employed": D(440), "shares": D(50), "price": D(700), "prev_revenue": D(400), "prev_pat": D(50), "cash": D(30),
       "total_income": D(500), "ronw_pct": D(15), "price_lo": D(650)}


def fld(n, v, page=1, status=V.VERIFIED):
    return ExtractedField(name=n, value=v, doc_id="d", page=page, status=status)


def test_extraction_accuracy_counts_wrong_missing_and_expected_missing():
    gold = {"a": {"value": 1}, "b": {"value": 2}, "c": {"value": 3}, "d": {"value": None}, "e": {"value": None}}
    f = [fld("a", D(1)), fld("b", D(9)), ExtractedField(name="c", status=V.MISSING), ExtractedField(name="d", status=V.MISSING),
         fld("e", D(5))]
    r = M.extraction_accuracy(gold, f)
    assert [x["match"] for x in r.rows] == [True, False, False, True, False] and r.score == 40 and r.passed is False
    assert M.extraction_accuracy({"a": {"value": "1,000"}}, [fld("a", D(1000))]).score == 100   # format-insensitive
    assert M.extraction_accuracy({"a": {"value": 1}}, [ExtractedField(name="a", value=D(1), status=V.CONFLICT)]).score == 0


def test_numerical_accuracy_detects_a_wrong_formula_and_sample_mismatch():
    good = standard_pack(FIN, "FY26")
    assert M.numerical_accuracy(good, FIN).score == 100
    bad = [m.model_copy() for m in good]
    bad[1].result = bad[1].result + D("0.001")                               # tampered pat_margin
    r = M.numerical_accuracy(bad, FIN)
    assert r.passed is False and [x["metric"] for x in r.rows if not x["match"]] == ["pat_margin"]
    sample = {"pat_margin": D(60) / D(500), "pe": D("1")}                    # pe in 'sample' is wrong
    r = M.numerical_accuracy(good, FIN, sample)
    assert [x["metric"] for x in r.rows if not x["match"]] == ["pe"]
    nodata = standard_pack({"pat": D(1)}, "FY26")                            # missing inputs: no fabricated numbers
    assert M.numerical_accuracy(nodata, {"pat": D(1)}).score == 100


def test_reference_agrees_with_hand_calc():
    ref = M.reference_metrics(FIN)
    from fractions import Fraction as Fr
    assert ref["pat_margin"] == Fr(12, 100) and ref["pe"] == Fr(700 * 50, 60) and ref["ev_to_sales"] == Fr(35000 + 40 - 30, 500)


def test_traceability_catches_missing_page_and_value_not_on_page():
    text = {("d", 1): "price band 700 per share"}
    f = [fld("ok", D(700)), fld("wrong_page", D(999)), ExtractedField(name="nopage", value=D(1), doc_id="d"),
         fld("gone", D(700), page=7)]
    r = M.traceability(f, [], lambda d, p: text.get((d, p)))
    assert {x["fact"]: x["reason"] for x in r.rows if not x["ok"]} == {
        "wrong_page": "value not found on cited page", "nopage": "no file/page", "gone": "cited page unavailable"}
    assert r.score == 25
    m = CalculatedMetric(metric="x", result=D(1), formula="", inputs={}, unit="")
    assert M.traceability([], [m], lambda d, p: "").score == 0                # calc without lineage is untraceable


def _policy_setup():
    inp = IPOInputs(D(650), D(700), D(57282100), D(6000000), [D(1), D(2), D(3)], [Rating("A", "stable", "issuer")])
    return inp, [Scenario("A", D(40_000_000))], Exposure(D(0), D(0), D(0), D(0), D("1e9"), D("1e9"), D("1e9"))


def test_missing_input_mutation_passes_for_real_engine_and_catches_a_leaky_one():
    inp, sc, ex = _policy_setup(); cfg = unlocked(load_rules())
    assert M.missing_input_mutation(inp, sc, ex, run_all, cfg) == []

    def leaky(i, s, e, c, chk):                                              # always passes the bank-holding rule
        tests, blocked = run_all(i, s, e, c, chk)
        for t in tests:
            if t.rule_id == "BANK_HOLDING_MAX":
                t.status = S.PASS
        return tests, blocked
    leaks = M.missing_input_mutation(inp, sc, ex, leaky, cfg)
    assert any("BANK_HOLDING_MAX" in x for x in leaks)


def test_policy_coverage_flags_absent_rule_and_leaks():
    inp, sc, ex = _policy_setup(); tests, blocked = run_all(inp, sc, ex, unlocked(load_rules()), "sha256:benchmark")
    assert M.policy_coverage(tests, ["A"], blocked, []).score == 100
    r = M.policy_coverage([t for t in tests if t.rule_id != "STOP_LOSS"], ["A"], None, ["leak"])
    assert r.score < 100 and r.passed is False


def test_productivity_math_and_unmeasured():
    r = M.productivity(480, 120, 60)                                         # system = 2 + 60 = 62 min
    assert round(r.score, 2) == round((1 - 62 / 480) * 100, 2) and r.passed is True
    assert M.productivity(100, 0, 50).passed is False                        # exactly 50% < 60%
    assert M.productivity(None, 1, 1).passed is None


def test_weighted_score_excludes_unmeasured():
    rs = [M.Result("extraction_accuracy", 100, True, "", []), M.Result("numerical_accuracy", 50, False, "", []),
          M.Result("productivity", None, None, "", [])]
    score, w = M.weighted_score(rs)
    assert w == 40 and score == (100 * 20 + 50 * 20) / 40


def test_usability_audit_runs_on_real_fields():
    r = M.usability_audit([fld("a", D(5))])
    assert r.score == 100 and all(s["ok"] for s in r.rows)
    assert M.usability_audit([ExtractedField(name="x", status=V.MISSING)]).score is None


def test_short_text_page_is_not_treated_as_scanned(tmp_path):
    from app.ingest.parse import parse_pdf
    d = fitz.open(); p = d.new_page(); p.insert_text((72, 72), "Fresh issue 0")        # < 40 chars, real text
    d.new_page()                                                                       # blank
    d.save(str(tmp_path / "x.pdf"))
    a, b = parse_pdf(tmp_path / "x.pdf")
    assert a.method == "text" and "Fresh issue" in a.text and b.method == "blank"


def test_cli_exit_code_and_reports(tmp_path):
    spec = Path("benchmark/demo/spec.yaml")
    code = main([str(spec), "--out", str(tmp_path)])
    rep = json.loads((tmp_path / "report.json").read_text())
    assert code == 1                                                         # synthetic pack misses targets: must fail loudly
    assert {c["criterion"] for c in rep["criteria"]} == set(M.TARGETS) and (tmp_path / "report.md").exists()
    byname = {c["criterion"]: c for c in rep["criteria"]}
    assert byname["numerical_accuracy"]["passed"] and byname["extraction_accuracy"]["passed"] is False


def test_llm_flag_refuses_when_unconfigured(monkeypatch, tmp_path, capsys):
    for k in ("IPO_LLM", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert main(["benchmark/demo/spec.yaml", "--out", str(tmp_path), "--llm"]) == 2
    assert "IPO_LLM" in capsys.readouterr().err
    assert not (tmp_path / "report.json").exists()          # no misleading no-LLM report written


def test_llm_mode_uses_both_llms_and_is_recorded(monkeypatch, tmp_path):
    import app.llm_factory as lf
    calls = {"ext": 0, "nar": 0}

    class Ext:
        def extract(self, *a): calls["ext"] += 1; return None
    class Nar:
        model = "fake"
        def draft(self, *a, **k): calls["nar"] += 1; return "Qualitative text only."
    monkeypatch.setattr(lf, "get_extractor", lambda *a: Ext())
    monkeypatch.setattr(lf, "get_narrator", lambda *a: Nar())
    main(["benchmark/demo/spec.yaml", "--out", str(tmp_path), "--llm"])
    rep = json.loads((tmp_path / "report.json").read_text())
    assert rep["mode"] == "with LLM" and calls["ext"] > 0 and calls["nar"] > 0
    main(["benchmark/demo/spec.yaml", "--out", str(tmp_path)])
    assert json.loads((tmp_path / "report.json").read_text())["mode"].startswith("no LLM")
