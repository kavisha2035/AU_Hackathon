"""Local OCR for scanned / image-only pages.

Principles
- OCR runs locally (RapidOCR on onnxruntime). Page images never leave the machine, which matters
  because the Investment Policy extract is confidential.
- Failure is loud. A page we cannot read raises an OCRError subclass; it is never returned as an
  empty page. Callers decide whether to abort or surface it to the reviewer.
- Every OCR page carries a real confidence (mean line confidence) and a minimum threshold.
"""
from __future__ import annotations
import os, re
from dataclasses import dataclass, field
from typing import Protocol


class OCRError(RuntimeError):
    """Base class: a page needed OCR and we could not produce trustworthy text."""
    def __init__(self, message: str, page: int | None = None):
        super().__init__(message)
        self.page = page


class OCRUnavailableError(OCRError):
    """Page has no usable text layer and no OCR engine is installed."""


class OCRFailedError(OCRError):
    """The engine raised, or found no text on a page that is visibly not blank."""


class LowOCRConfidenceError(OCRError):
    """OCR produced text but the confidence is below the configured minimum."""
    def __init__(self, message: str, page: int | None = None, confidence: float | None = None):
        super().__init__(message, page)
        self.confidence = confidence


def min_confidence() -> float:
    try:
        return float(os.environ.get("IPO_OCR_MIN_CONFIDENCE", "0.60"))
    except ValueError:
        return 0.60


@dataclass
class OCRLine:
    text: str
    conf: float
    x0: float; y0: float; x1: float; y1: float   # pixel box on the rendered page

    @property
    def yc(self) -> float: return (self.y0 + self.y1) / 2
    @property
    def h(self) -> float: return max(1.0, self.y1 - self.y0)


@dataclass
class OCRResult:
    text: str
    confidence: float
    lines: list[OCRLine] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)


class Engine(Protocol):
    def __call__(self, png: bytes) -> list[OCRLine]: ...


_engine: Engine | None = None
_installed = False          # True when a caller installed the engine (tests): such output is never cached


def set_engine(engine: Engine | None) -> None:
    """Install an engine (tests, or a site-specific one). None restores the default lookup."""
    global _engine, _installed
    _engine = engine
    _installed = engine is not None


def _rapid_engine() -> Engine:
    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError as e:
        raise OCRUnavailableError(
            "no OCR engine installed: this page has no text layer. "
            "Install one with `pip install rapidocr-onnxruntime` (see README, OCR section)") from e
    ocr = RapidOCR()

    def run(png: bytes) -> list[OCRLine]:
        res, _ = ocr(png)
        out = []
        for box, text, conf in (res or []):
            xs = [p[0] for p in box]; ys = [p[1] for p in box]
            out.append(OCRLine(str(text), float(conf), min(xs), min(ys), max(xs), max(ys)))
        return out
    return run


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = _rapid_engine()
    return _engine


# --- numeric clean-up ------------------------------------------------------------------------
_NUMLIKE = re.compile(r"^[\d,.\-()%OoIl|]+$")
_CONFUSE = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "|": "1"})


def fix_numeric_token(tok: str) -> str:
    """OCR commonly reads 0 as O and 1 as l/I inside figures. Repair only tokens that are
    overwhelmingly numeric (at least 2 real digits and only digit-like characters) so words are never touched."""
    if not _NUMLIKE.match(tok):
        return tok
    digits = sum(c.isdigit() for c in tok)
    if digits < 2:
        return tok
    return tok.translate(_CONFUSE)


def clean_text(s: str) -> str:
    return " ".join(fix_numeric_token(t) for t in s.split(" "))


# --- layout: lines -> rows -> table cells ------------------------------------------------------
def group_rows(lines: list[OCRLine]) -> list[list[OCRLine]]:
    """Cluster boxes into visual rows by vertical centre, each row left-to-right."""
    rows: list[list[OCRLine]] = []
    for ln in sorted(lines, key=lambda l: (l.yc, l.x0)):
        if rows:
            ref = rows[-1]
            yc = sum(l.yc for l in ref) / len(ref)
            hh = sum(l.h for l in ref) / len(ref)
            if abs(ln.yc - yc) <= 0.5 * max(hh, ln.h):
                ref.append(ln); continue
        rows.append([ln])
    for r in rows:
        r.sort(key=lambda l: l.x0)
    return rows


def _row_cells(row: list[OCRLine], gap: float) -> list[str]:
    """Merge neighbouring boxes closer than `gap` px; remaining gaps are column breaks."""
    cells: list[list[OCRLine]] = []
    for ln in row:
        if cells and ln.x0 - cells[-1][-1].x1 <= gap:
            cells[-1].append(ln)
        else:
            cells.append([ln])
    return [" ".join(l.text for l in c).strip() for c in cells]


def build_tables(rows: list[list[OCRLine]], page_w: float) -> list[list[list[str]]]:
    """A table = >= 2 consecutive rows that each split into >= 2 cells. Where possible, the grid is
    only a convenience; text-row extraction works off `text` and does not depend on it."""
    gap = max(12.0, page_w * 0.012)
    tables: list[list[list[str]]] = []
    cur: list[list[str]] = []
    for r in rows:
        cells = _row_cells(r, gap)
        if len(cells) >= 2:
            cur.append(cells)
        else:
            if len(cur) >= 2: tables.append(cur)
            cur = []
    if len(cur) >= 2: tables.append(cur)
    return tables


def _cache_dir():
    import os
    from pathlib import Path
    if os.environ.get("IPO_OCR_CACHE", "on").lower() == "off" or _installed:     # an installed (test) engine is never cached
        return None
    return Path(os.environ.get("IPO_OCR_CACHE_DIR", "data/ocr_cache"))


def _cached(png: bytes, engine) -> list[OCRLine]:
    """Raw engine output keyed by the sha256 of the rendered page image: the same scan is read once, then loaded from disk.
    Local only (the cache holds the page text, so it lives under data/, which is not committed)."""
    import hashlib, json
    d = _cache_dir()
    if d is None:
        return engine(png)
    f = d / (hashlib.sha256(png).hexdigest() + ".json")
    if f.exists():
        try:
            return [OCRLine(**x) for x in json.loads(f.read_text(encoding="utf-8"))]
        except (ValueError, TypeError):
            pass                                                   # unreadable cache entry: read the page again
    lines = engine(png)
    d.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps([vars(l) for l in lines]), encoding="utf-8")
    return lines


def read_page(png: bytes, page: int, page_w: float, with_tables: bool = True,
              threshold: float | None = None) -> OCRResult:
    """OCR one page image. Raises an OCRError subclass unless the text is trustworthy."""
    thr = min_confidence() if threshold is None else threshold
    engine = get_engine()                      # may raise OCRUnavailableError
    try:
        lines = _cached(png, engine)
    except OCRError:
        raise
    except Exception as e:
        raise OCRFailedError(f"OCR engine failed on page {page}: {type(e).__name__}: {e}", page) from e
    lines = [l for l in lines if l.text.strip()]
    if not lines:
        raise OCRFailedError(f"OCR found no text on page {page}, which is not blank", page)
    conf = sum(l.conf for l in lines) / len(lines)
    if conf < thr:
        raise LowOCRConfidenceError(
            f"OCR confidence {conf:.2f} on page {page} is below the minimum {thr:.2f}; "
            f"supply a cleaner scan or review the page manually", page, conf)
    for l in lines:
        l.text = clean_text(l.text)
    rows = group_rows(lines)
    # one cell per line, like a text layer, so the same text-row parsers work on OCR pages
    text = "\n".join(l.text for r in rows for l in r)
    return OCRResult(text, conf, lines, build_tables(rows, page_w) if with_tables else [])
