"""PDF parsing: per-page text (PyMuPDF), tables (pdfplumber), OCR fallback for scanned pages,
page images for reviewer evidence. Each page records how its text was obtained."""
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
import fitz  # PyMuPDF
from app.ingest.ocr import OCRError, OCRUnavailableError, read_page

MAX_OCR_PX = 2400     # longest side of an image sent to the OCR engine
MIN_TEXT_CHARS = 40  # below this a page is a candidate for OCR


@dataclass
class ParsedPage:
    page: int                      # 1-based, always the page number in the source PDF
    text: str
    method: str                    # "text" | "ocr" | "blank" (verified visually empty) | "unreadable" (on_unreadable="mark" only)
    tables: list[list[list[str]]] = field(default_factory=list)
    ocr_confidence: float | None = None   # mean line confidence; only set when method == "ocr"
    error: str | None = None              # why the page is unreadable (method == "unreadable")


def _garbled(text: str) -> bool:
    """A text layer whose characters are mostly control codes (a font without a usable encoding map) carries no readable
    text even though it is not empty; such a page must be OCRed, not trusted."""
    t = text.strip()
    if not t:
        return False
    ctrl = sum(1 for ch in t if ord(ch) < 32 and ch not in "\n\r\t")
    return ctrl / len(t) > 0.05 and sum(ch.isalnum() for ch in t) < MIN_TEXT_CHARS


def _is_visually_blank(pg: "fitz.Page") -> bool:
    """True only if the rendered page is (almost) pure white. A page we cannot read must never be
    mistaken for a blank one, so emptiness is checked on the pixels, not inferred from missing text."""
    pix = pg.get_pixmap(dpi=50, colorspace=fitz.csGRAY)
    s = pix.samples
    dark = sum(1 for b in s if b < 200)
    return dark <= max(3, len(s) // 20000)


def parse_pdf(path: str | Path, pages: list[int] | None = None, with_tables: bool = False,
              ocr_dpi: int = 300, on_page=None, ocr: bool = True,
              on_unreadable: str = "raise") -> list[ParsedPage]:
    """pages: 1-based subset (use the RHP section index to avoid parsing all 554 pages).
    on_page(done, total): called after each page (may raise to abort, e.g. on cancellation).

    A page with no usable text layer is OCRed locally. If it cannot be read the call raises an
    OCRError subclass (OCRUnavailableError / OCRFailedError / LowOCRConfidenceError) naming the
    file and page; it never returns empty text for an unreadable page. ocr=False raises
    OCRUnavailableError for such pages instead of running the engine.
    on_unreadable="mark" (for whole-document scans that only index pages) returns such pages as
    method="unreadable" with the reason in .error and empty text, so the caller must check them;
    the default "raise" aborts on the first unreadable page."""
    out: list[ParsedPage] = []
    path = Path(path)
    plumber = None
    if with_tables:
        import pdfplumber
        plumber = pdfplumber.open(str(path))
    try:
        with fitz.open(str(path)) as doc:
            todo = list(pages or range(1, doc.page_count + 1))
            for k, n in enumerate(todo):
                if on_page:
                    on_page(k, len(todo))
                pg = doc[n - 1]
                text = pg.get_text("text")
                method, conf, tables = "text", None, []
                # needs OCR = (almost) no text layer AND the page is not provably fine without it.
                # A short page of real vector text (a title plus one table row) stays a text page.
                garbled = _garbled(text)
                if len(text.strip()) < MIN_TEXT_CHARS or garbled:
                    has_images = bool(pg.get_images(full=True))
                    if not has_images and text.strip() and not garbled:
                        pass                                    # short but genuine text page
                    elif not has_images and _is_visually_blank(pg):
                        method = "blank"                        # verified empty, recorded as such
                    else:
                        try:
                            if not ocr:
                                raise OCRUnavailableError(
                                    f"{path.name} page {n} has no text layer and OCR is disabled", n)
                            # large-format pages (newspaper advertisements are ~1500 pt wide) are rendered so the longest
                            # side stays within MAX_OCR_PX: 300 dpi on such a page is a 60-megapixel image
                            dpi = max(72, int(min(ocr_dpi, MAX_OCR_PX * 72 / max(pg.rect.width, pg.rect.height))))
                            res = read_page(pg.get_pixmap(dpi=dpi).tobytes("png"), n, pg.rect.width * dpi / 72, with_tables)
                            text, conf, method, tables = res.text, res.confidence, "ocr", res.tables
                        except OCRError as e:
                            if not e.args[0].startswith(path.name):
                                e.args = (f"{path.name}: {e.args[0]}",)
                            if on_unreadable != "mark":
                                raise
                            out.append(ParsedPage(n, "", "unreadable", [], None, e.args[0]))
                            continue
                if plumber is not None and method == "text":
                    tables = [[[c or "" for c in row] for row in t] for t in plumber.pages[n - 1].extract_tables()]
                out.append(ParsedPage(n, text, method, tables, conf))
            if on_page:
                on_page(len(todo), len(todo))
    finally:
        if plumber:
            plumber.close()
    return out


def render_page_png(path: str | Path, page: int, dpi: int = 110) -> bytes:
    """Page image shown beside the value when extraction/OCR is uncertain."""
    with fitz.open(str(path)) as doc:
        return doc[page - 1].get_pixmap(dpi=dpi).tobytes("png")


def toc(path: str | Path) -> list[tuple[int, str, int]]:
    """(level, title, page) from the PDF outline; input for the RHP section index."""
    with fitz.open(str(path)) as doc:
        return [(l, t, p) for l, t, p in doc.get_toc()]
