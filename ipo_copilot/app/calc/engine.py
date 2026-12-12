"""Deterministic calculations on unrounded Decimals. No LLM involvement."""
from __future__ import annotations
from decimal import Decimal
from app.core.models import CalculatedMetric

D = Decimal


def safe_div(metric: str, num: Decimal | None, den: Decimal | None, formula: str,
             unit: str, period: str | None = None, allow_negative_den: bool = False) -> CalculatedMetric:
    inputs = {"numerator": num, "denominator": den}
    exc = None
    res = None
    if num is None or den is None:
        exc = "input missing"
    elif den == 0:
        exc = "division by zero"
    elif den < 0 and not allow_negative_den:
        exc = "negative denominator"
    else:
        res = num / den
    return CalculatedMetric(metric=metric, result=res, formula=formula, inputs=inputs,
                            unit=unit, period=period, exception=exc)


def post_issue_mcap(price: Decimal | None, shares: Decimal | None) -> CalculatedMetric:
    inputs = {"price": price, "post_issue_shares": shares}
    if price is None or shares is None:
        return CalculatedMetric(metric="post_issue_mcap", result=None, formula="price * post_issue_shares",
                                inputs=inputs, unit="INR", exception="input missing")
    return CalculatedMetric(metric="post_issue_mcap", result=price * shares,
                            formula="price * post_issue_shares", inputs=inputs, unit="INR")


def growth(metric: str, cur: Decimal | None, prev: Decimal | None, period: str) -> CalculatedMetric:
    m = safe_div(metric, None if cur is None or prev is None else cur - prev, prev,
                 "(current - previous) / previous", "ratio", period)
    return m


def margin(metric: str, profit: Decimal | None, revenue: Decimal | None, period: str) -> CalculatedMetric:
    return safe_div(metric, profit, revenue, "profit / revenue", "ratio", period)


def utilisation_headroom(existing: Decimal, proposed: Decimal, limit: Decimal) -> tuple[Decimal, Decimal]:
    """Utilisation = (existing+proposed)/limit ; Headroom = limit-(existing+proposed)."""
    total = existing + proposed
    return total / limit, limit - total
