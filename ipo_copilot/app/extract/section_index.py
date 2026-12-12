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


def pages_for(index: list[Section], wanted: str, cap: int = 40) -> list[int]:
    """Pages of the best-matching section (exact, then containment). Empty if not found."""
    w = _norm(wanted)
    best = next((s for s in index if _norm(s.title) == w), None) or \
        next((s for s in index if w in _norm(s.title) or _norm(s.title) in w), None)
    return [] if best is None else list(range(best.start, min(best.end, best.start + cap - 1) + 1))
