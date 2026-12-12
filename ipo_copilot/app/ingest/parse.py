"""PDF parsing: per-page text (PyMuPDF), tables (pdfplumber), OCR fallback for scanned pages,
page images for reviewer evidence. Each page records how its text was obtained."""
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
import fitz  # PyMuPDF

MIN_TEXT_CHARS = 40  # below this a page is treated as scanned


@dataclass
class ParsedPage:
    page: int                      # 1-based
    text: str
    method: str                    # "text" | "ocr" | "ocr_unavailable"
    tables: list[list[list[str]]] = field(default_factory=list)
    ocr_confidence: float | None = None


def _ocr(png: bytes) -> tuple[str, float] | None:
    """Try PaddleOCR, then Tesseract. None if neither installed."""
    try:
        import numpy as np, cv2
        from paddleocr import PaddleOCR
        img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
        res = PaddleOCR(use_angle_cls=True, lang="en").ocr(img)
        lines = [(l[1][0], l[1][1]) for r in (res or []) for l in (r or [])]
        if lines:
            return "\n".join(t for t, _ in lines), sum(c for _, c in lines) / len(lines)
        return "", 0.0
    except ImportError:
        pass
    try:
        import io, pytesseract
        from PIL import Image
        return pytesseract.image_to_string(Image.open(io.BytesIO(png))), 0.6
    except Exception:
        return None


def parse_pdf(path: str | Path, pages: list[int] | None = None, with_tables: bool = False,
              ocr_dpi: int = 200) -> list[ParsedPage]:
    """pages: 1-based subset (use the RHP section index to avoid parsing all 554 pages)."""
    out: list[ParsedPage] = []
    plumber = None
    if with_tables:
        import pdfplumber
        plumber = pdfplumber.open(str(path))
    with fitz.open(str(path)) as doc:
        for n in pages or range(1, doc.page_count + 1):
            pg = doc[n - 1]
            text = pg.get_text("text")
            method, conf = "text", None
            # scanned = (almost) no text layer AND (nothing at all, or the page is built from images).
            # A short page with real text (a title plus one table row) is still a text page.
            sparse = len(text.strip()) < MIN_TEXT_CHARS
            if sparse and (not text.strip() or pg.get_images(full=True)):
                r = _ocr(pg.get_pixmap(dpi=ocr_dpi).tobytes("png"))
                if r is None:
                    method = "ocr_unavailable"
                else:
                    text, conf = r; method = "ocr"
            tables = []
            if plumber is not None and method == "text":
                tables = [[[c or "" for c in row] for row in t] for t in plumber.pages[n - 1].extract_tables()]
            out.append(ParsedPage(n, text, method, tables, conf))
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
