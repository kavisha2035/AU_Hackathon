"""Length of a financial period in months, read from a column header or a period label.
Used so comparability checks (growth, margins, annual multiples) use the actual period each value covers.
Indian fiscal year: 1 April - 31 March."""
from __future__ import annotations
import re

_MONTH_NO = {"january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8,
             "september": 9, "october": 10, "november": 11, "december": 12}
_WORDS = {"three": 3, "six": 6, "nine": 9, "twelve": 12}


def stub_months(label: str) -> int | None:
    """Months in a part-year column from its header text ("For the period ended June 30,", "nine months ended")."""
    low = " ".join((label or "").lower().split())
    w = list(re.finditer(r"\b(three|six|nine|twelve)\s+months?\b", low))
    if w:
        return _WORDS[w[-1].group(1)]
    n = list(re.finditer(r"\b(\d{1,2})\s*(?:-|\s)?months?\b", low))
    if n and 1 <= int(n[-1].group(1)) <= 12:
        return int(n[-1].group(1))
    m = list(re.finditer(r"ended\s+(" + "|".join(_MONTH_NO) + r")\b", low))
    if m:
        k = (_MONTH_NO[m[-1].group(1)] - 3) % 12          # months elapsed since 1 April
        return k or 12
    return None


def label_months(period: str | None) -> int | None:
    """Months implied by a period label: FY26 / FY2026 -> 12, 9MFY26 / 9M -> 9, H1FY26 -> 6, Q1FY26 -> 3. Else None."""
    p = (period or "").strip().upper().replace(" ", "")
    if re.fullmatch(r"(FY)?(19|20)?\d{2}", p) and p.startswith("FY"):
        return 12
    m = re.match(r"^(\d{1,2})M", p)
    if m and 1 <= int(m.group(1)) <= 12:
        return int(m.group(1))
    if re.match(r"^H[12]", p):
        return 6
    if re.match(r"^Q[1-4]", p):
        return 3
    return None
