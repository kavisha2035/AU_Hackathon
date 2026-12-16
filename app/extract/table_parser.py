"""Rule-based extractor over parsed tables: finds a row whose label matches an alias,
returns the numeric cell. Independent of the LLM (dual extraction)."""
from __future__ import annotations
import re
from decimal import Decimal, InvalidOperation
from app.ingest.parse import ParsedPage

_N = re.compile(r"\(?-?\s*\d[\d,]*(?:\.\d+)?\)?")


def parse_number(cell: str) -> Decimal | None:
    m = _N.search(cell.replace("₹", ""))
    if not m:
        return None
    raw = m.group(0)
    neg = raw.strip().startswith("(") or raw.strip().startswith("-")
    try:
        v = Decimal(re.sub(r"[^\d.]", "", raw))
    except InvalidOperation:
        return None
    return -v if neg else v


def period_matcher(period: str):
    """Regex matching header cells for an Indian financial year label such as 'FY24'
    (FY24, FY 2024, 2023-24, 'March 31, 2024', '31 Mar 2024'). Returns None for labels it can't read."""
    m = re.fullmatch(r"FY\s*(?:20)?(\d{2})", period.strip(), re.I)
    if not m:
        return None
    yy = int(m.group(1)); y, prev = 2000 + yy, 2000 + yy - 1
    mar = r"mar(?:ch)?"
    pats = [rf"\bfy\s*-?\s*(?:20)?{yy:02d}(?!\d)(?!\s*[-–/]\s*\d)",
            rf"\b{prev}\s*[-–/]\s*(?:20)?{yy:02d}\b",
            rf"\b{mar}[\s.,-]*31[\s.,-]*(?:20)?{yy:02d}\b", rf"\b31[\s.,-]*{mar}[\s.,-]*(?:20)?{yy:02d}\b"]
    rx = re.compile("|".join(pats), re.I)
    return lambda cell: bool(rx.search(cell or ""))


def _period_col(table, period: str) -> int | None:
    """Column index of the period in this table's header, only if exactly one column matches."""
    match = period_matcher(period)
    if match is None:
        return None
    cols = {j for row in table for j, c in enumerate(row) if match(c or "")}
    return cols.pop() if len(cols) == 1 else None


def find_in_tables(pages: list[ParsedPage], aliases: list[str], col: int | None = None,
                   period: str | None = None) -> list[dict]:
    """col: which numeric column (0-based among numeric cells). Default: first.
    period (when col is None): locate the column from the table header; tables whose header does not
    identify the period exactly once are skipped, never guessed."""
    out = []
    for pg in pages:
        for table in pg.tables:
            hc = _period_col(table, period) if (period and col is None) else None
            if period and col is None and hc is None:
                continue
            for row in table:
                label = (row[0] or "").lower() if row else ""
                if not any(a.lower() in label for a in aliases):
                    continue
                if hc is not None:
                    v = parse_number(row[hc]) if hc < len(row) and row[hc] else None
                    if v is not None:
                        out.append({"value": v, "page": pg.page, "excerpt": " | ".join(c or "" for c in row)})
                    continue
                nums = [(c, parse_number(c)) for c in row[1:] if c]
                nums = [(c, v) for c, v in nums if v is not None]
                i = col or 0
                if i < len(nums):
                    out.append({"value": nums[i][1], "page": pg.page, "excerpt": " | ".join(c or "" for c in row)})
    return out
