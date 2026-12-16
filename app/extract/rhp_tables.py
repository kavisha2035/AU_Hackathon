"""Deterministic reads of RHP content that is a list or a table rather than a single value: the heading lines of
"Our Strengths" / "Our Strategies", the Book Running Lead Managers, the objects of the offer and the "Comparison of
accounting ratios with listed industry peers" table. Nothing is generated or summarised: each item is text or a number
printed in the document, with its page. A part that cannot be read comes back empty (the IC note then says so)."""
from __future__ import annotations
import re
from decimal import Decimal
from app.extract.table_parser import parse_number

_NUM = re.compile(r"^\(?-?[\d,]+(?:\.\d+)?\)?$")
_TYPE = {"consolidated", "standalone"}


def _lines(page) -> list[tuple[str, bool]]:
    """[(text, all_bold)] for each text line of a PyMuPDF page."""
    out = []
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            spans = [s for s in ln["spans"] if s["text"].strip()]
            if spans:
                out.append(("".join(s["text"] for s in spans).strip(), all(s["flags"] & 16 for s in spans)))
    return out


def _headings(doc, title: str, stop: tuple[str, ...]) -> tuple[list[str], int | None]:
    """Bold heading lines between the page line `title` and the next of `stop` (consecutive bold lines are one heading)."""
    start = None
    for i, pg in enumerate(doc):
        if i < 100:
            continue                                   # the table of contents / summary pages carry the same words
        if any(t == title for t, _ in _lines(pg)):
            start = i
            break
    if start is None:
        return [], None
    out, cur, on = [], [], False
    for i in range(start, min(start + 25, len(doc))):
        for t, bold in _lines(doc[i]):
            if t == title:
                on = True
                continue
            if not on:
                continue
            if bold and t.isupper() and t != title and any(t.startswith(s) for s in stop):
                if cur:
                    out.append(" ".join(cur))
                return out, start + 1
            if bold and not t.isupper():
                cur.append(t)
            elif cur:
                out.append(" ".join(cur)); cur = []
    if cur:
        out.append(" ".join(cur))
    return out, start + 1


_TABLE_HEAD = ("particulars", "geography", "amount", "percentage", "total", "name of", "category", "sr.", "s. no")


def _is_heading(h: str) -> bool:
    """A real heading is a phrase: not a bold table header or a row of figures."""
    return len(h.split()) >= 4 and not re.search(r"\d{2}", h) and not h.lower().startswith(_TABLE_HEAD)


def _brlms(doc) -> list[str]:
    for i in range(min(8, len(doc))):
        t = doc[i].get_text()
        a = t.find("NAME AND LOGO OF THE BOOK RUNNING LEAD MANAGERS")
        if a < 0:
            continue
        seg = t[a:t.find("REGISTRAR TO THE OFFER", a)]
        names = []
        for ln in seg.splitlines():
            ln = ln.strip()
            if re.search(r"\b(Limited|Private Limited|LLP|Ltd\.?)$", ln) and not ln.startswith("("):
                names.append(ln)
        return names
    return []


def _objects(doc) -> dict | None:
    for i in range(100, len(doc)):
        t = " ".join(doc[i].get_text().split())
        m = re.search(r"OBJECTS OF THE OFFER (The objects of the Offer are .*?)(?: For further details|$)", t)
        if m:
            return {"text": m.group(1).strip(), "page": i + 1}
    return None


def _num(tok: str):
    if tok.upper() == "NA":
        return None
    return parse_number(tok)


def _peers(doc) -> list[dict]:
    for i in range(100, len(doc)):
        t = doc[i].get_text()
        if "Comparison of accounting ratios with listed industry peers" not in t or "Closing" not in t:
            continue
        body = t[t.index("Comparison of accounting ratios"):]
        body = body[:body.find("Source:")] if "Source:" in body else body
        toks = [x.strip() for x in body.splitlines()[1:] if x.strip()]
        # header cells end at 'NAV' '(₹ per' 'share)'
        k = max((j for j, x in enumerate(toks) if x.lower().startswith("share)")), default=-1)
        toks = toks[k + 1:]
        rows, name = [], []
        j = 0
        while j < len(toks):
            if toks[j].lower() in _TYPE:
                vals = toks[j + 1:j + 9]
                if len(vals) == 8 and all(_NUM.match(v) or v.upper() == "NA" for v in vals):
                    n = _num
                    rows.append({"name": " ".join(name).strip(), "basis": toks[j], "revenue_inr_mn": n(vals[0]), "face_value": n(vals[1]),
                                 "close_price": n(vals[2]), "pe": n(vals[3]), "eps_basic": n(vals[4]), "eps_diluted": n(vals[5]),
                                 "ronw_pct": n(vals[6]), "nav": n(vals[7]), "page": i + 1})
                    name, j = [], j + 9
                    continue
            name.append(toks[j])
            j += 1
        return [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in r.items()} for r in rows]
    return []


def read_rhp_extras(path) -> dict:
    import fitz
    doc = fitz.open(str(path))
    strengths, sp = _headings(doc, "OUR STRENGTHS", ("OUR STRATEGIES",))
    strategies, tp = _headings(doc, "OUR STRATEGIES", ("OUR ", "LOCATION", "INTELLECTUAL", "SALES", "BUSINESS", "RESEARCH", "COMPETITION"))
    strengths, strategies = [h for h in strengths if _is_heading(h)], [h for h in strategies if _is_heading(h)]
    return {"strengths": strengths, "strengths_page": sp, "strategies": strategies, "strategies_page": tp,
            "brlms": _brlms(doc), "objects": _objects(doc), "peers": _peers(doc)}
