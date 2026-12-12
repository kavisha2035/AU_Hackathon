"""Citation verification and number guard."""
from __future__ import annotations
import re
from decimal import Decimal, InvalidOperation

_MULT = {"lakh": Decimal("1e5"), "lakhs": Decimal("1e5"), "crore": Decimal("1e7"), "crores": Decimal("1e7"),
         "cr": Decimal("1e7"), "million": Decimal("1e6"), "mn": Decimal("1e6")}
_NUM = re.compile(r"(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|crores?|cr|million|mn)?", re.I)


def extract_numbers(text: str) -> list[Decimal]:
    """All numbers in text, normalised to base units (commas, ₹, lakh/crore handled).
    Both the raw and scaled form are returned so either representation matches."""
    out: list[Decimal] = []
    for m in _NUM.finditer(text):
        try:
            v = Decimal(m.group(1).replace(",", ""))
        except InvalidOperation:
            continue
        out.append(v)
        if m.group(2):
            out.append(v * _MULT[m.group(2).lower()])
    return out


def citation_ok(value: Decimal | str, page_text: str, tol: Decimal = Decimal("0")) -> bool:
    """True if value appears on the cited page. Strings: normalised substring match."""
    if isinstance(value, str):
        norm = lambda s: re.sub(r"\s+", " ", s).strip().lower()
        return norm(value) in norm(page_text)
    return any(abs(n - value) <= tol for n in extract_numbers(page_text))


_PLACEHOLDER = re.compile(r"\{([a-z0-9_]+)\}")


def fill_placeholders(narrative: str, records: dict[str, str]) -> str:
    missing = [k for k in _PLACEHOLDER.findall(narrative) if k not in records]
    if missing:
        raise ValueError(f"unfilled placeholders: {missing}")
    return _PLACEHOLDER.sub(lambda m: records[m.group(1)], narrative)


def number_guard(filled_text: str, allowed: set[Decimal]) -> list[Decimal]:
    """Return figures in narrative that match no record. Non-empty => reject narrative."""
    bad: list[Decimal] = []
    for m in _NUM.finditer(filled_text):
        v = Decimal(m.group(1).replace(",", ""))
        forms = {v} | ({v * _MULT[m.group(2).lower()]} if m.group(2) else set())
        if not forms & allowed:
            bad.append(v)
    return bad
