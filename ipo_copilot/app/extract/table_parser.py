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


def find_in_tables(pages: list[ParsedPage], aliases: list[str], col: int | None = None) -> list[dict]:
    """col: which numeric column (0-based among numeric cells) e.g. a period column. Default: first."""
    out = []
    for pg in pages:
        for table in pg.tables:
            for row in table:
                label = (row[0] or "").lower() if row else ""
                if any(a.lower() in label for a in aliases):
                    nums = [(c, parse_number(c)) for c in row[1:]]
                    nums = [(c, v) for c, v in nums if v is not None]
                    i = col or 0
                    if i < len(nums):
                        out.append({"value": nums[i][1], "page": pg.page,
                                    "excerpt": " | ".join(row)})
    return out
