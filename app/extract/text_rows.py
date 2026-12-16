"""Rule-based extraction from page TEXT for statements whose tables have no ruling lines.

Many RHP financial tables extract as one text line per cell:
    Revenue from Operations / 360.08 / 3,626.48 / 4,690.80 / 4,281.89
so a row is a label followed by a run of numeric lines. The column headers arrive the same way
(`For the period ended June 30, / 2026 / For the year ended March 31, / 2026 / 2025 / 2024`),
so the period of each column is read from the header, never assumed. A page whose header can't be
read, or a row whose cell count doesn't match the header, yields nothing rather than a guess."""
from __future__ import annotations
import re
from decimal import Decimal
from app.calc.periods import stub_months
from app.extract.table_parser import parse_number
from app.ingest.parse import ParsedPage

_NUM = re.compile(r"^\(?-?\s*[\d,]+(?:\.\d+)?\s*\)?$")
_YEAR = re.compile(r"^(19|20)\d{2}$")
_NIL = {"-", "–", "—"}
_MARK = re.compile(r"\s*[*#†‡^]+$")        # trailing footnote mark on a cell: "2026*", "(3.20)*"


def _is_cell(line: str) -> bool:
    return bool(_NUM.match(line)) or line in _NIL


def _runs(text: str) -> list[tuple[str, list[str]]]:
    """[(label, [numeric cells])]: label = the non-numeric lines since the previous numeric run."""
    out, label, cells = [], [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        bare = _MARK.sub("", line)
        if bare and _is_cell(bare):
            cells.append(bare)
        else:
            if cells:
                out.append((" ".join(label), cells)); label, cells = [], []
            label.append(line)
    if cells:
        out.append((" ".join(label), cells))
    return out


def _header_cols(label: str, cells: list[str]) -> list[str] | None:
    """Period tags for a run of year numbers, or None if the run is not a header."""
    if not cells or not all(_YEAR.match(c) for c in cells):
        return None
    fy = [m.end() for m in re.finditer(r"march\s*31", label, re.I)]
    part = [m.end() for m in re.finditer(r"june|september|december|period|quarter|month", label, re.I)]
    if fy and not (part and part[-1] > fy[-1]):      # the cue closest to the year cells decides ("...March 31," vs "...June 30,")
        return [f"FY{c[-2:]}" for c in cells]
    if part:
        return ["STUB"] * len(cells)             # part-year column: never mistaken for a fiscal year
    return [f"FY{c[-2:]}" for c in cells]


def _header_months(label: str, tags: list[str]) -> list[int | None]:
    """Months covered by each header column: a fiscal-year column is 12; a part-year column is read from the label."""
    return [12 if t.startswith("FY") else stub_months(label) for t in tags]


def _label_matches(label: str, aliases: list[str]) -> bool:
    """Alias matches the row label by containment; an alias starting with '$' must match the END of the label
    (so '$total equity' does not match 'Total Equity and Liabilities')."""
    low = " ".join(label.lower().split()).rstrip(" :*.")
    return any(low.endswith(a[1:].lower()) if a.startswith("$") else a.lower() in low for a in aliases)


def find_in_text_rows(pages: list[ParsedPage], aliases: list[str], period: str, nil_ok: bool = False) -> list[dict]:
    """First row per page whose label contains an alias, value taken from the column headed `period` (e.g. FY26).
    A '-' cell is a printed nil. It is skipped unless the field says a dash means nil (nil_ok, for statement line items
    that print '-' when there is nothing): then it is returned as 0 with nil=True so the reviewer sees why."""
    out = []
    want = period.strip().upper()
    if want == "Q1FY27":
        want = "STUB"                 # the part-year column (three months ended 30 Jun 2026): never a fiscal year
    for pg in pages:
        cols: list[str] = []
        mons: list[int | None] = []
        building = False
        for label, cells in _runs(pg.text):
            hc = _header_cols(label, cells)
            if hc is not None:
                hm = _header_months(label, hc)
                cols, mons = ((cols + hc), (mons + hm)) if building else (hc, hm)   # consecutive year runs form one header
                building = True
                continue
            building = False
            if not cols or not _label_matches(label, aliases):
                continue
            if len(cells) != len(cols) or cols.count(want) != 1:
                continue                                    # cell count / header mismatch: abstain
            cell = cells[cols.index(want)]
            if cell in _NIL:
                if nil_ok:
                    out.append({"value": Decimal(0), "page": pg.page, "period_months": mons[cols.index(want)], "nil": True,
                                "excerpt": f"{label[-90:]} | " + " | ".join(cells)})
                    break
                continue
            v = parse_number(cell)
            if v is not None:
                out.append({"value": v, "page": pg.page, "period_months": mons[cols.index(want)],
                            "excerpt": f"{label[-90:]} | " + " | ".join(cells)})
                break
    return out


def find_patterns(pages: list[ParsedPage], patterns: list[str]) -> list[dict]:
    """Regex over whitespace-flattened page text. Group 1 is the value. Returns [{value, page, excerpt}] in
    page order; a captured '[●]' is reported as a placeholder (value None) so it is never read as a number."""
    out = []
    for pg in pages:
        flat = " ".join(pg.text.split())
        for pat in patterns:
            m = re.search(pat, flat, re.I)
            if m:
                v = (m.group(1) if m.groups() else m.group(0)).strip()
                a = max(0, m.start() - 30); b = min(len(flat), m.end() + 30)
                out.append({"value": None if "●" in v else v, "placeholder": "●" in v,
                            "page": pg.page, "excerpt": flat[a:b]})
    return out
