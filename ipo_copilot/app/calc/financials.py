"""Financial, valuation and return metrics. All Decimal, unrounded, with formula + lineage."""
from __future__ import annotations
from decimal import Decimal
from app.calc.engine import safe_div
from app.core.models import CalculatedMetric

D = Decimal


def _m(n) -> str:
    return "?M" if n is None else f"{n}M"


def growth_yoy(metric, cur, prev, cur_months=12, prev_months=12, period=None) -> CalculatedMetric:
    """Flags non-comparable periods (e.g. 9M vs FY) instead of computing."""
    if cur_months is None or prev_months is None:       # length not established: comparability is not assumed
        if cur is not None and prev is not None:
            return CalculatedMetric(metric=metric, result=None, formula="(cur - prev) / prev",
                                    inputs={"cur": cur, "prev": prev}, unit="ratio", period=period,
                                    exception=f"period length unknown ({_m(cur_months)} vs {_m(prev_months)}): comparability not confirmed")
        cur_months = prev_months = 12                      # an input is missing anyway: reported as such below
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


# flow inputs each metric uses; margins need the same period length, return/multiple metrics need a full year
_FLOWS = {"ebitda_margin": ["ebitda", "revenue"], "pat_margin": ["pat", "total_income"]}
_ANNUAL = {"roe": ["pat"], "pe_lower_band": ["pat"], "mcap_to_sales": ["revenue"], "roce": ["ebit"], "eps": ["pat"], "pe": ["pat"], "ev_to_ebitda": ["ebitda"], "ev_to_sales": ["revenue"]}


def _check_periods(out: list[CalculatedMetric], months: dict) -> None:
    """Withhold a number whose inputs cover different (or non-annual) periods instead of computing it silently."""
    for m in out:
        if m.result is None:
            continue
        keys = _FLOWS.get(m.metric)
        if keys:
            ms = {k: months.get(k) for k in keys}
            if None in ms.values():
                why = f"period length unknown for {', '.join(k for k, x in ms.items() if x is None)}: comparability not confirmed"
            elif len(set(ms.values())) > 1:
                why = "non-comparable periods (" + " vs ".join(f"{k} {x}M" for k, x in ms.items()) + ")"
            else:
                continue
        else:
            ms = {k: months.get(k) for k in _ANNUAL.get(m.metric, [])}
            bad = {k: x for k, x in ms.items() if x != 12}
            if not bad:
                continue
            why = "not a full-year period (" + ", ".join(f"{k} {_m(x)}" for k, x in bad.items()) + \
                  "); ratio is not annualised" if None not in bad.values() else \
                  "period length unknown for " + ", ".join(bad) + ": annual basis not confirmed"
        m.result, m.exception = None, why


def standard_pack(v: dict[str, Decimal | None], period: str, months: dict[str, int | None] | None = None) -> list[CalculatedMetric]:
    """months: actual period length of each flow input (revenue, ebitda, pat, ebit, prev_revenue, prev_pat), from the
    extracted fields. When given, growth / margins / annual ratios are only computed for comparable periods; when
    omitted (legacy callers, spreadsheets) every input is taken to be a full year.
    v keys: revenue, ebitda, pat, total_debt, net_worth, capital_employed, ebit, total_assets,
    shares (post-issue), price, prev_revenue, prev_pat, cash. Missing key => 'input missing'."""
    g = v.get
    mo = months or {}
    gm = (lambda k: mo.get(k)) if months is not None else (lambda k: 12)
    avg_nw = None if g("net_worth") is None or g("prev_net_worth") is None else (g("net_worth") + g("prev_net_worth")) / 2   # unrounded
    out = [
        ratio("ebitda_margin", g("ebitda"), g("revenue"), "ebitda / revenue", period=period),
        ratio("pat_margin", g("pat"), g("total_income"), "pat / total_income", period=period),
        growth_yoy("revenue_growth", g("revenue"), g("prev_revenue"), gm("revenue"), gm("prev_revenue"), period=period),
        growth_yoy("pat_growth", g("pat"), g("prev_pat"), gm("pat"), gm("prev_pat"), period=period),
        ratio("debt_to_equity", g("total_debt"), g("net_worth"), "total_debt / net_worth", period=period),
        ratio("roe", g("pat"), avg_nw, "pat / average_net_worth", period=period),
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
        ratio("mcap_to_sales", mcap, g("revenue"), "mcap / revenue", "x", period),
        ratio("pe_lower_band", None if g("price_lo") is None or g("shares") is None else g("price_lo") * g("shares"), g("pat"),
              "mcap_floor / pat", "x", period),
    ]
    for m in out:
        if m.metric == "pe":
            m.formula = "mcap at upper band / pat"
        if m.metric == "pe_lower_band":
            m.formula = "mcap at lower band / pat"
        if m.metric == "roe":
            m.formula = "pat / average(net_worth, prev_net_worth)"
            m.inputs = {"pat": g("pat"), "net_worth": g("net_worth"), "prev_net_worth": g("prev_net_worth")}
    if months is not None:
        _check_periods(out, months)
    for m in out:                       # lineage: record the raw inputs for exception visibility
        if m.exception == "input missing":
            m.exception = "input missing: " + ", ".join(k for k, x in m.inputs.items() if x is None)
    return out
