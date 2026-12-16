from decimal import Decimal as D
import yaml
from app.calc.anchor import Allocation, analyse
from app.calc.financials import growth_yoy, standard_pack
from app.core.models import CheckStatus as S
from app.policy.rating import Rating, evaluate
from app.policy.runner import Exposure, IPOInputs, Scenario, load_rules, run_all


def test_financials():
    m = {x.metric: x for x in standard_pack({"revenue": D(200), "pat": D(30), "net_worth": D(300), "shares": D(10),
                                             "price": D(100), "prev_revenue": D(100), "prev_pat": D(0), "total_income": D(200)}, "FY26")}
    assert m["pat_margin"].result == D("0.15") and m["revenue_growth"].result == D(1)
    assert m["pat_growth"].exception == "division by zero"
    assert m["pe"].result == D(1000) / D(30)
    assert "ebitda" in m["ebitda_margin"].exception
    assert growth_yoy("g", D(2), D(1), 9, 12).exception.startswith("non-comparable")


def test_anchor():
    a = [Allocation(f"i{i}", "mutual_fund" if i % 2 else "foreign", D(10), D(100 + i), D(5), D(5)) for i in range(12)]
    r = analyse(a, D(1000))
    assert r["total_shares"] == 120 and r["anchor_share_of_qib_pct"] == D(12)
    assert r["lockin_30d_pct"] == 50 and r["category_split_pct"]["insurer"] == 0
    assert r["exceptions"] == [] and analyse(a)["exceptions"]
    top = sum(sorted((x.amount for x in a), reverse=True)[:10]) / sum(x.amount for x in a) * 100
    assert r["top10_share_pct"] == top


def test_rating():
    assert evaluate([Rating("BBB-", "stable", "issuer")])[0] == S.PASS
    assert evaluate([Rating("BBB-", "negative", "issuer")])[0] == S.FAIL
    st, _, why = evaluate([Rating("BBB+", "stable", "facility")])
    assert st == S.CONDITIONAL and "accepts" in why                       # facility rating: pass only if a reviewer accepts it as the issuer rating
    assert evaluate([Rating("BB", "stable", "facility")])[0] == S.MANUAL_REVIEW
    assert evaluate([])[0] == S.MANUAL_REVIEW
    assert evaluate([Rating("AA", "stable", "issuer"), Rating("BB", "stable", "issuer")])[0] == S.MANUAL_REVIEW


def _inputs():
    return IPOInputs(D(650), D(700), D(57282100), D(6000000), [D(1), D(2), D(3)], [Rating("A", "stable", "issuer")])


def test_run_blocked_until_locked():
    cfg = load_rules()
    t, why = run_all(_inputs(), [Scenario("A", D(10) * D("1e7"))], Exposure(D(0), D(0), D(0), D(0), D(1e9), D(1e9), D(1e9)), cfg, "x")
    assert why and all(x.status == S.MANUAL_REVIEW for x in t)


def test_run_locked_results():
    cfg = load_rules(); cfg["policy_checksum"] = "sha256:abc"
    for r in cfg["rules"]: r["verified"] = True; r["clause"] = "SYNTHETIC-TEST"
    exp = Exposure(D(0), D(0), D(0), D(45) * D("1e7"), D("1e9"), D("1e9"), D("1e9"))
    inp = _inputs(); inp.lot = D(21)
    t, why = run_all(inp, [Scenario("A", D(4) * D("1e7"), D(25)), Scenario("B", D(10) * D("1e7"), D(1)), Scenario("C", None)],
                     exp, cfg, "sha256:abc")
    assert why is None
    g = {(x.rule_id, x.scenario): x.status for x in t}
    assert g[("CREDIT_RATING", None)] == S.PASS and g[("STOP_LOSS", None)] == S.MONITORING
    assert g[("MIN_MCAP", None)] == S.PASS                      # 650*5.7cr shares = 3723cr
    assert g[("INDUSTRY_GROUP_MAX", "A")] == S.PASS and g[("INDUSTRY_GROUP_MAX", "B")] == S.FAIL
    assert g[("INDUSTRY_GROUP_MAX", "C")] == S.MANUAL_REVIEW    # missing bid never passes
    assert g[("BANK_HOLDING_MAX", "A")] == S.PASS
    assert len([x for x in t if x.scenario == "A"]) == 5        # bank holding + 4 limits
