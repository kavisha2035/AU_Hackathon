"""Financial, valuation and return metrics. All Decimal, unrounded, with formula + lineage."""
from __future__ import annotations
from decimal import Decimal
from app.calc.engine import safe_div
from app.core.models import CalculatedMetric

D = Decimal


def growth_yoy(metric, cur, prev, cur_months=12, prev_months=12, period=None) -> CalculatedMetric:
    """Flags non-comparable periods (e.g. 9M vs FY) instead of computing."""
    if cur_months != prev_months:
        return CalculatedMetric(metric=metric, result=None, formula="(cur - prev) / prev",
                                inputs={"cur": cur, "prev": prev}, unit="ratio", period=period,
                                exception=f"non-comparable periods ({cur_months}M vs {prev_months}M)")
    num = None if cur is None or prev is None else cur - prev
    return safe_div(metric, num, prev, "(cur - prev) / prev", "ratio", period)


def ratio(metric, num, den, formula, unit="ratio", period=None, allow_negative_den=False):
    m = safe_div(metric, num, den, formula, unit, period, allow_negative_den)
    n, d = (x.strip() for x in formula.rsplit(" / ", 1))      # name inputs for lineage
    m.inputs = {n: num, d: den}
    return m


def standard_pack(v: dict[str, Decimal | None], period: str) -> list[CalculatedMetric]:
    """v keys: revenue, ebitda, pat, total_debt, net_worth, capital_employed, ebit, total_assets,
    shares (post-issue), price, prev_revenue, prev_pat, cash. Missing key => 'input missing'."""
    g = v.get
    out = [
        ratio("ebitda_margin", g("ebitda"), g("revenue"), "ebitda / revenue", period=period),
        ratio("pat_margin", g("pat"), g("revenue"), "pat / revenue", period=period),
        growth_yoy("revenue_growth", g("revenue"), g("prev_revenue"), period=period),
        growth_yoy("pat_growth", g("pat"), g("prev_pat"), period=period),
        ratio("debt_to_equity", g("total_debt"), g("net_worth"), "total_debt / net_worth", period=period),
        ratio("roe", g("pat"), g("net_worth"), "pat / net_worth", period=period),
        ratio("roce", g("ebit"), g("capital_employed"), "ebit / capital_employed", period=period),
        ratio("eps", g("pat"), g("shares"), "pat / post_issue_shares", "INR", period),
    ]
    # ev = mcap + total_debt - cash
    mcap = None if g("price") is None or g("shares") is None else g("price") * g("shares")
    ev = None if mcap is None or g("total_debt") is None or g("cash") is None else mcap + g("total_debt") - g("cash")
    out += [
        ratio("pe", mcap, g("pat"), "mcap / pat", "x", period),
        ratio("price_to_book", mcap, g("net_worth"), "mcap / net_worth", "x", period),
        ratio("ev_to_ebitda", ev, g("ebitda"), "ev / ebitda", "x", period),
        ratio("ev_to_sales", ev, g("revenue"), "ev / revenue", "x", period),
    ]
    for m in out:                       # lineage: record the raw inputs for exception visibility
        if m.exception == "input missing":
            m.exception = "input missing: " + ", ".join(k for k, x in m.inputs.items() if x is None)
    return out
