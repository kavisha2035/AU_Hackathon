"""Financial unit detection and conversion for statements printed 'in ₹ million', '(Rs. in lakhs)', '₹ crore' ...

Detection reads the unit statement from the document page itself; it never assumes. Outcomes:
  ok         exactly one unit stated        -> value can be converted to the field's configured unit
  ambiguous  two or more different units    -> no conversion, a human must decide
  missing    no unit statement found        -> no conversion, a human must confirm
Unit codes: INR, INR_thousand, INR_lakh, INR_mn, INR_cr, INR_bn. Conversion is exact (Decimal)."""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from decimal import Decimal

FACTOR = {"INR": Decimal(1), "INR_thousand": Decimal(10) ** 3, "INR_lakh": Decimal(10) ** 5,
          "INR_mn": Decimal(10) ** 6, "INR_cr": Decimal(10) ** 7, "INR_bn": Decimal(10) ** 9}
_WORDS = {"thousand": "INR_thousand", "thousands": "INR_thousand", "lakh": "INR_lakh", "lakhs": "INR_lakh",
          "lac": "INR_lakh", "lacs": "INR_lakh", "million": "INR_mn", "millions": "INR_mn", "mn": "INR_mn",
          "crore": "INR_cr", "crores": "INR_cr", "cr": "INR_cr", "billion": "INR_bn", "billions": "INR_bn", "bn": "INR_bn"}
_UNIT = r"(thousands?|lakhs?|lacs?|millions?|mn|crores?|cr|billions?|bn)"
_CUR = r"(?:₹|rs\.?|inr|rupees)"
# 'in ₹ million' / '(in million)' / '₹ in crore' / 'Rs. lakhs' / 'INR million'. A bare number between the currency
# sign and the unit ('₹ 2,000 crore') is a quantity in running text, not a table unit statement, so it never matches.
_PATTERNS = [re.compile(rf"\bin\s+(?:{_CUR}\s*)?{_UNIT}\b(?!\s+(?:equity\s+)?shares)", re.I),
             re.compile(rf"{_CUR}\s*(?:in\s+)?{_UNIT}\b(?!\s+(?:equity\s+)?shares)", re.I)]


@dataclass
class UnitInfo:
    status: str                       # ok | ambiguous | missing
    unit: str | None = None
    found: list[str] = field(default_factory=list)
    evidence: str = ""


def detect_unit(text: str) -> UnitInfo:
    flat = " ".join((text or "").split())
    hits: dict[str, str] = {}
    for rx in _PATTERNS:
        for m in rx.finditer(flat):
            code = _WORDS[m.group(1).lower()]
            hits.setdefault(code, flat[max(0, m.start() - 15): m.end() + 25])
    if not hits:
        return UnitInfo("missing")
    if len(hits) > 1:
        return UnitInfo("ambiguous", None, sorted(hits), "; ".join(f"{k}: …{v}…" for k, v in hits.items()))
    (code, ev), = hits.items()
    return UnitInfo("ok", code, [code], ev)


def detect_unit_near(page_texts: dict[int, str], page: int, lookback: int = 2) -> UnitInfo:
    """Unit for a value cited on `page`: that page if it states one, else the nearest earlier page (a statement
    continued over pages states its unit once). Ambiguity on the nearest page that states anything is kept."""
    for p in range(page, page - lookback - 1, -1):
        if p in page_texts:
            info = detect_unit(page_texts[p])
            if info.status != "missing":
                return info
    return UnitInfo("missing")


def convert(value: Decimal, src: str, dst: str) -> Decimal:
    """Exact conversion between unit codes (e.g. 1,000 INR_mn -> 100 INR_cr)."""
    if src not in FACTOR or dst not in FACTOR:
        raise ValueError(f"unknown unit {src!r} or {dst!r}")
    return value * FACTOR[src] / FACTOR[dst]


def is_money_unit(unit: str | None) -> bool:
    return bool(unit) and unit in FACTOR and unit != "INR"
