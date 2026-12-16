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


_MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                       "september", "october", "november", "december"], 1)}
_DATE_TEXT = re.compile(r"\b([A-Za-z]+\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+,?\s+\d{4}|\d{1,2}-[A-Za-z]{3,9}-\d{4})\b")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_date(raw: str):
    """'October 15, 2026' / '15th October 2026' -> datetime.date, else None (never guesses an ambiguous or short form)."""
    from datetime import date
    t = re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", raw.replace(",", " ")).split()
    if len(t) == 1 and re.fullmatch(r"\d{1,2}-[A-Za-z]{3,9}-\d{4}", t[0]):          # exchange style: 15-Oct-2026
        t = t[0].split("-")
        t[1] = next((k for k in _MONTHS if k.startswith(t[1].lower()) and len(t[1]) >= 3), t[1])
    if len(t) != 3:
        return None
    try:
        if t[0].isdigit():
            d, m, y = int(t[0]), _MONTHS.get(t[1].lower()), int(t[2])
        else:
            m, d, y = _MONTHS.get(t[0].lower()), int(t[1]), int(t[2])
        return date(y, m, d) if m else None
    except (ValueError, TypeError):
        return None


def citation_ok(value: Decimal | str, page_text: str, tol: Decimal = Decimal("0")) -> bool:
    """True if value appears on the cited page. Strings: normalised substring match; an ISO date (2026-10-15) is cited
    when the page prints that calendar date in any of the written forms above."""
    if isinstance(value, str) and _ISO.match(value):
        for m in _DATE_TEXT.finditer(re.sub(r"\s+", " ", page_text)):
            d = parse_date(m.group(1))
            if d and d.isoformat() == value:
                return True
    if isinstance(value, str):
        norm = lambda s: re.sub(r"\s+", " ", s).strip().lower()
        return norm(value) in norm(page_text)
    if value < 0:
        # A negative figure is cited only if the page prints it as a loss: "(1,029.03)" or "-1,029.03". The unsigned
        # digits alone could be a different (positive) number, so they do not verify a negative value.
        mag = abs(value)
        for m in re.finditer(r"(\(|[-\u2212\u2013])\s*(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d+)?)\s*\)?", page_text, re.I):
            try:
                if abs(Decimal(m.group(2).replace(",", "")) - mag) <= tol:
                    return True
            except InvalidOperation:
                continue
        return False
    if value == 0 and re.search(r"\bnil\b", page_text, re.I):
        return True        # a stated zero: "Nil" is how the page prints 0 (only zero gets this allowance)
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
