"""RHP section index: map each mandatory field to the pages of its RHP section,
so only those pages reach the extractors (never the whole 554-page document)."""
from __future__ import annotations
import re
from dataclasses import dataclass


@dataclass
class Section:
    title: str; start: int; end: int  # 1-based inclusive page range


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()


def build_index(toc: list[tuple[int, str, int]], page_count: int, max_level: int = 2) -> list[Section]:
    """From PDF outline (level, title, page). A section ends where the next
    same-or-higher-level entry begins."""
    entries = [(l, t, p) for l, t, p in toc if l <= max_level and p > 0]
    out = []
    for i, (lvl, title, page) in enumerate(entries):
        end = page_count
        for l2, _, p2 in entries[i + 1:]:
            if l2 <= lvl:
                end = max(page, p2 - 1 if p2 > page else p2); break
        out.append(Section(title, page, end))
    return out


def build_index_from_text(page_texts: dict[int, str], titles: list[str]) -> list[Section]:
    """Fallback when the PDF has no outline: find known section titles as headings
    (first line(s) of a page), ignoring contents-page hits."""
    hits: list[tuple[int, str]] = []
    for t in titles:
        key = _norm(t)
        cands = [p for p, tx in sorted(page_texts.items())
                 if key in _norm(" ".join(tx.strip().splitlines()[:3]))]
        if cands:
            hits.append((cands[-1] if len(cands) > 1 and cands[0] < 15 else cands[0], t))
    hits.sort()
    last = max(page_texts) if page_texts else 0
    return [Section(t, p, (hits[i + 1][0] - 1) if i + 1 < len(hits) else last) for i, (p, t) in enumerate(hits)]


def section_names(wanted) -> list[str]:
    """`rhp_section` may be one title or a list of acceptable titles (RHPs differ in naming)."""
    return [wanted] if isinstance(wanted, str) else list(wanted or [])


def pages_for(index: list[Section], wanted, cap: int = 40) -> list[int]:
    """Pages of the best-matching section for each acceptable title (exact, then containment), merged in
    page order. `cap` limits pages per section. Empty if none found."""
    pages: set[int] = set()
    for name in section_names(wanted):
        w = _norm(name)
        best = next((s for s in index if _norm(s.title) == w), None) or \
            next((s for s in index if w in _norm(s.title) or _norm(s.title) in w), None)
        if best is not None:
            pages.update(range(best.start, min(best.end, best.start + cap - 1) + 1))
    return sorted(pages)


# ---- text contents page (RHPs often have no PDF outline, only a printed "TABLE OF CONTENTS") ----------
_ENTRY = re.compile(r"^(?P<title>.*?\S)\s*\.{2,}\s*(?P<page>\d{1,4})\s*$")


def _printed_offset(page_texts: dict[int, str]) -> int:
    """PDF page - printed page number, from the number alone on the first line of body pages (mode)."""
    from collections import Counter
    votes = Counter()
    for pdf_page, tx in page_texts.items():
        first = next((l.strip() for l in tx.splitlines() if l.strip()), "")
        if first.isdigit() and 0 < int(first) <= pdf_page:
            votes[pdf_page - int(first)] += 1
    return votes.most_common(1)[0][0] if votes else 0


def parse_contents(page_texts: dict[int, str], search_first: int = 40) -> list[Section]:
    """Index from a printed contents page: 'TITLE ........ 106' lines (titles may wrap onto the next line).
    Printed page numbers are converted to PDF pages. Returns [] when no contents page is found."""
    def entry_count(tx: str) -> int:
        return sum(bool(_ENTRY.match(re.sub(r"(\.\s*){3,}", " ... ", l).strip())) for l in tx.splitlines())

    toc_pages = [p for p, tx in sorted(page_texts.items())
                 if p <= search_first and entry_count(tx) >= 5
                 and re.search(r"contents", " ".join(tx.strip().splitlines()[:3]), re.I)]
    if not toc_pages:
        return []
    entries: list[tuple[str, int]] = []
    for p in range(toc_pages[0], toc_pages[-1] + 1):
        buf = ""
        for raw in page_texts.get(p, "").splitlines():
            line = re.sub(r"(\.\s*){3,}", " ... ", raw).strip()
            if not line or re.fullmatch(r"(table of )?contents", line, re.I):
                continue
            m = _ENTRY.match(line)
            if m:
                entries.append(((buf + " " + m["title"]).strip(), int(m["page"]))); buf = ""
            else:
                buf = (buf + " " + line).strip()
    off = _printed_offset(page_texts)
    last = max(page_texts)
    front = [Section("Cover and front matter", 1, toc_pages[0] - 1)] if toc_pages[0] > 1 else []
    starts = sorted({pg + off for _, pg in entries})
    out = []
    for title, pg in entries:
        start = pg + off
        nxt = next((x for x in starts if x > start), None)
        out.append(Section(title, start, (nxt - 1) if nxt else last))
    return front + out
