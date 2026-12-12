"""Evaluates the generated IPO Working's live formulas (pure-Python `formulas` engine; no Excel needed)
and compares every result with the Python calc engine. Skipped unless `pip install -e ".[xlcheck]"`."""
from decimal import Decimal as D
import pytest
formulas = pytest.importorskip("formulas")
from app.calc.engine import post_issue_mcap, utilisation_headroom
from app.calc.financials import standard_pack
from app.generate.working import write_working

FIN = {"revenue": D("2100"), "ebitda": D("510"), "pat": D("310"), "total_debt": D("400"), "net_worth": D("1800"),
       "ebit": D("450"), "capital_employed": D("2300"), "shares": D("57.2821"), "price": D("700"),
       "prev_revenue": D("1500"), "prev_pat": D("200"), "cash": D("150")}


def evaluate(path):
    res = formulas.ExcelModel().loads(str(path)).finish().calculate()
    def get(ref):
        sheet, c = ref.split("!")
        for k, v in res.items():
            if k.upper().endswith(f"[{path.name.upper()}]{sheet.upper()}'!{c.upper()}"):
                return v.value[0][0]
        raise KeyError(ref)
    return get


def close(a, b):
    if b is None:                       # engine could not compute: Excel must show a flag, never a number
        return isinstance(a, str)
    return abs(float(a) - float(b)) <= 1e-9 * max(1.0, abs(float(b)))


def test_every_metric_formula_matches_python_engine(tmp_path):
    x = tmp_path / "w.xlsx"
    cells = write_working(x, [], FIN, [], {}, [], None, [])
    get = evaluate(x)
    pack = {m.metric: m.result for m in standard_pack(FIN, "FY26")}
    pack["post_issue_mcap"] = post_issue_mcap(FIN["price"], FIN["shares"]).result
    assert set(cells) == set(pack)
    for name, ref in cells.items():
        assert close(get(ref), pack[name]), (name, get(ref), pack[name])


def test_limit_utilisation_and_headroom_match_engine(tmp_path):
    x = tmp_path / "w.xlsx"
    ex, cap, bid = D("1000"), D("5000"), D("400")
    write_working(x, [], FIN, [("A", bid)], {"issuer": (ex, cap)}, [], None, [])
    get = evaluate(x)
    util, head = utilisation_headroom(ex, bid, cap)
    assert close(get("Scenarios!D3"), util) and close(get("Scenarios!D5"), head)


def test_missing_input_and_zero_denominator_do_not_produce_numbers(tmp_path):
    x = tmp_path / "w.xlsx"
    fin = {**FIN, "net_worth": D("0"), "revenue": None, "prev_pat": D("-50"), "ebitda": D("-1")}
    cells = write_working(x, [], fin, [("A", None)], {"issuer": (D("1"), D("5"))}, [], None, [])
    get = evaluate(x)
    assert get(cells["debt_to_equity"]) == "division by zero"            # flagged, not a number
    assert get(cells["ebitda_margin"]) == "input missing"
    assert get(cells["pat_growth"]) == "negative denominator"            # negative base: no misleading growth figure
    assert get(cells["ev_to_ebitda"]) == "negative denominator"
    # engine agrees on every one of these flags
    pack = {m.metric: m.exception for m in standard_pack(fin, "FY26")}
    assert pack["debt_to_equity"] == "division by zero" and pack["pat_growth"] == "negative denominator"
    assert pack["ebitda_margin"].startswith("input missing")
    assert get("Scenarios!D3") == "manual review"                         # no bid amount: never a utilisation figure
