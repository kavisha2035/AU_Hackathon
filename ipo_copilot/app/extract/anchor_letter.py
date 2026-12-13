"""Per-investor anchor allocation from the issuer's anchor intimation letter (a table of investors).

Deterministic: rows are read from the page text with one pattern (serial, name, shares, % of anchor portion, price, amount in INR),
every row keeps its page, and the table is accepted only if the rows add up to the letter's own TOTAL row (shares and amount).
The investor *category* is taken only where the letter itself states it: the letter lists the mutual-fund schemes and the life
insurers in separate tables and gives their totals in words; everything else stays 'other' (unclassified by the letter).
Nothing here knows a company name or figure."""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from decimal import Decimal

from app.extract.multidoc import normalise_text

D = Decimal
NUM = r"[\d,]+"
ROW = re.compile(rf"(?<![\d,.])(\d{{1,3}})\.\s+([^%]+?)\s+({NUM})\s+(\d+\.\d+)%\s+({NUM}\.\d{{2}})\s+({NUM}\.\d{{2}})(?!\d)")
TOTAL = re.compile(rf"TOTAL\s+({NUM})\s+(\d+\.\d+)%\s+({NUM}\.\d{{2}})")
GROUP = re.compile(rf"Out of the total allocation of ({NUM}) Equity Shares to the Anchor Investors, ({NUM}) Equity Shares \(i\.e\. [\d.]+% of the total "
                   rf"allocation to Anchor Investors\) were allocated to (\d+) ([A-Za-z ]+?)(?: applied through a total of (\d+)| \(through (\d+)|, whose)")


def _num(s: str) -> Decimal:
    return D(s.replace(",", ""))


@dataclass
class LetterRow:
    investor: str
    shares: Decimal
    pct: Decimal
    price: Decimal
    amount: Decimal
    page: int
    section: str = "all"       # which table of the letter it came from: "all" | "mutual_fund" | "insurer"


@dataclass
class AnchorLetter:
    rows: list[LetterRow] = field(default_factory=list)        # the main table (every investor)
    total_shares: Decimal | None = None
    total_amount: Decimal | None = None
    groups: list[dict] = field(default_factory=list)           # {"kind", "shares", "entities", "schemes", "rows": [LetterRow], "page"}
    problems: list[str] = field(default_factory=list)          # reconciliation failures; a non-empty list means "do not trust"


def _tables(text: str) -> list[tuple[int, int]]:
    """(start, end) of each table: from its first row up to and including its TOTAL row."""
    out, pos = [], 0
    for m in TOTAL.finditer(text):
        out.append((pos, m.end())); pos = m.end()
    return out


def parse_letter(pages: dict[int, str]) -> AnchorLetter:
    """pages: {page number: raw page text}. Pages are joined so a table that continues over pages stays one table."""
    order = sorted(pages)
    flat, spans = "", []                                   # char offset -> page
    for pg in order:
        t = normalise_text(pages[pg]); spans.append((len(flat), pg)); flat += t + " "
    page_at = lambda off: next(pg for start, pg in reversed(spans) if off >= start)
    res = AnchorLetter()
    totals = list(TOTAL.finditer(flat))
    if not totals:
        res.problems.append("no TOTAL row found in the anchor letter")
        return res
    prev = 0
    tables = []
    for i, tm in enumerate(totals):
        rows = [LetterRow(m.group(2).strip(), _num(m.group(3)), D(m.group(4)), _num(m.group(5)), _num(m.group(6)), page_at(m.start()))
                for m in ROW.finditer(flat, prev, tm.start())]
        tables.append((rows, tm, prev)); prev = tm.end()
    # the group sentences ("Out of the total allocation ... were allocated to 12 domestic Mutual Funds") precede their tables
    gsent = [(g.start(), g) for g in GROUP.finditer(flat)]
    first_rows, first_total, _ = tables[0]
    res.rows, res.total_shares, res.total_amount = first_rows, _num(first_total.group(1)), _num(first_total.group(3))
    if sum((r.shares for r in first_rows), D(0)) != res.total_shares:
        res.problems.append(f"investor rows add up to {sum((r.shares for r in first_rows), D(0))}, the letter's TOTAL says {res.total_shares}")
    if sum((r.amount for r in first_rows), D(0)) != res.total_amount:
        res.problems.append(f"investor amounts add up to {sum((r.amount for r in first_rows), D(0))}, the letter's TOTAL says {res.total_amount}")
    for rows, tm, start in tables[1:]:
        g = next((g for off, g in reversed(gsent) if off < tm.start() and off >= start - 1), None) or \
            next((g for off, g in reversed(gsent) if off < tm.start()), None)
        if g is None:
            continue
        kind = ("mutual_fund" if "mutual" in g.group(4).lower() else "insurer" if "insur" in g.group(4).lower() else "other")
        for r in rows:
            r.section = kind
        stated, entities = _num(g.group(2)), int(g.group(3))
        got = sum((r.shares for r in rows), D(0))
        if got != stated or got != _num(tm.group(1)):
            res.problems.append(f"{kind} table adds up to {got}; the letter states {stated} (table TOTAL {tm.group(1)})")
        res.groups.append({"kind": kind, "shares": stated, "entities": entities, "label": g.group(4).strip(),
                           "schemes": int(g.group(5) or g.group(6) or 0) or None, "rows": rows, "page": page_at(tm.start())})
    return res


def _key(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def to_allocations(letter: AnchorLetter) -> list[dict]:
    """Allocation records (investor, category, shares, amount) for the analysis. A row is a mutual fund / insurer only if the same
    investor appears in that category's own table of the letter. Rows are matched to a category table on the normalised name; a
    table row is used at most once, and a name that does not match falls back to an unused row with the same shares and amount.
    Anything the letter does not place in a table stays 'other' (unclassified)."""
    pool = []                                            # (category, key, shares, amount), each consumed once
    for g in letter.groups:
        cat = {"mutual_fund": "mutual_fund", "insurer": "insurer"}.get(g["kind"], "other")
        pool += [[cat, _key(r.investor), r.shares, r.amount] for r in g["rows"]]
    out = []
    for r in letter.rows:
        k = _key(r.investor)
        hit = next((p for p in pool if p[1] == k), None) or next((p for p in pool if (p[2], p[3]) == (r.shares, r.amount)), None)
        if hit:
            pool.remove(hit)
        out.append(dict(investor=r.investor, category=hit[0] if hit else "other", shares=r.shares, amount=r.amount, page=r.page))
    return out
