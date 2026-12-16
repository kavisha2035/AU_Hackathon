"""OCR for scanned / image-only pages: detection, page references, tables, and loud failure.

Most tests use a fake engine (deterministic, fast). The `real_engine` tests run RapidOCR on
synthetic image-only PDFs and are skipped when it is not installed."""
from pathlib import Path
import fitz, pytest
from app.ingest import ocr as O
from app.ingest.ocr import (OCRFailedError, OCRLine, OCRUnavailableError, LowOCRConfidenceError, OCRError)
from app.ingest.parse import parse_pdf


@pytest.fixture(autouse=True)
def reset_engine():
    O.set_engine(None)
    yield
    O.set_engine(None)


def L(text, x0, y0, x1=None, y1=None, conf=0.95):
    return OCRLine(text, conf, x0, y0, x1 if x1 is not None else x0 + 10 * len(text), y1 if y1 is not None else y0 + 20)


def image_only_pdf(path, pages):
    """Each page = rendered text embedded as one image, so there is no text layer."""
    d = fitz.open()
    for items in pages:
        src = fitz.open(); sp = src.new_page()
        for x, y, t in items:
            sp.insert_text((x, y), t, fontsize=14)
        np_ = d.new_page(); np_.insert_image(np_.rect, stream=sp.get_pixmap(dpi=150).tobytes("png"))
    d.save(str(path)); d.close()


def mixed_pdf(path):
    d = fitz.open()
    p = d.new_page(); p.insert_text((72, 72), "Capital structure: post issue shares 5,72,82,100 in total here")   # text page
    q = d.new_page(); q.insert_image(q.rect, stream=_png())                                                      # scanned page
    r = d.new_page()                                                                                              # blank page
    d.save(str(path)); d.close()


def _png():
    s = fitz.open(); p = s.new_page(); p.insert_text((72, 100), "scanned", fontsize=20)
    return p.get_pixmap(dpi=100).tobytes("png")


# ---- detection + page references --------------------------------------------------------------
def test_text_page_is_not_ocred_and_scanned_page_keeps_its_page_number(tmp_path):
    f = tmp_path / "m.pdf"; mixed_pdf(f)
    calls = []
    O.set_engine(lambda png: calls.append(1) or [L("Price band Rs. 665 to Rs. 700", 10, 10)])
    pp = parse_pdf(f)
    assert [p.page for p in pp] == [1, 2, 3]
    assert [p.method for p in pp] == ["text", "ocr", "blank"]
    assert len(calls) == 1                                      # only the scanned page hit the engine
    assert pp[1].page == 2 and "665" in pp[1].text and pp[1].ocr_confidence == pytest.approx(0.95)
    assert pp[0].ocr_confidence is None and pp[2].text == ""


def test_page_subset_preserves_original_numbers(tmp_path):
    f = tmp_path / "m.pdf"; mixed_pdf(f)
    O.set_engine(lambda png: [L("Floor price 665", 5, 5)])
    pp = parse_pdf(f, pages=[2])
    assert [(p.page, p.method) for p in pp] == [(2, "ocr")]


def test_blank_page_is_verified_not_assumed(tmp_path):
    f = tmp_path / "b.pdf"
    d = fitz.open(); d.new_page(); d.save(str(f)); d.close()
    O.set_engine(lambda png: pytest.fail("a blank page must not need OCR"))
    assert parse_pdf(f)[0].method == "blank"


def test_dark_image_page_is_not_mistaken_for_blank(tmp_path):
    f = tmp_path / "i.pdf"; image_only_pdf(f, [[(72, 100, "x")]])
    O.set_engine(lambda png: [])                                   # engine reads nothing
    with pytest.raises(OCRFailedError, match="no text"):
        parse_pdf(f)


# ---- explicit failure ------------------------------------------------------------------------
def test_no_engine_installed_raises_and_names_file_and_page(tmp_path, monkeypatch):
    f = tmp_path / "scan.pdf"; image_only_pdf(f, [[(72, 100, "hello")]])
    def missing():
        raise OCRUnavailableError("no OCR engine installed", None)
    monkeypatch.setattr(O, "_rapid_engine", missing)
    with pytest.raises(OCRUnavailableError, match="scan.pdf"):
        parse_pdf(f)


def test_engine_crash_raises_failed(tmp_path):
    f = tmp_path / "scan.pdf"; image_only_pdf(f, [[(72, 100, "hello")]])
    def boom(png): raise RuntimeError("model exploded")
    O.set_engine(boom)
    with pytest.raises(OCRFailedError, match="model exploded") as ei:
        parse_pdf(f)
    assert ei.value.page == 1


def test_low_confidence_raises(tmp_path):
    f = tmp_path / "scan.pdf"; image_only_pdf(f, [[(72, 100, "hello")]])
    O.set_engine(lambda png: [L("Rs 665", 1, 1, conf=0.30), L("Rs 700", 1, 40, conf=0.40)])
    with pytest.raises(LowOCRConfidenceError) as ei:
        parse_pdf(f)
    assert ei.value.confidence == pytest.approx(0.35) and ei.value.page == 1


def test_threshold_is_configurable(tmp_path, monkeypatch):
    f = tmp_path / "scan.pdf"; image_only_pdf(f, [[(72, 100, "hello")]])
    O.set_engine(lambda png: [L("Rs 665", 1, 1, conf=0.45)])
    with pytest.raises(LowOCRConfidenceError):
        parse_pdf(f)
    monkeypatch.setenv("IPO_OCR_MIN_CONFIDENCE", "0.40")
    assert parse_pdf(f)[0].method == "ocr"


def test_ocr_disabled_raises_instead_of_empty(tmp_path):
    f = tmp_path / "scan.pdf"; image_only_pdf(f, [[(72, 100, "hello")]])
    with pytest.raises(OCRUnavailableError, match="OCR is disabled"):
        parse_pdf(f, ocr=False)


def test_mark_mode_returns_unreadable_page_with_reason(tmp_path):
    f = tmp_path / "scan.pdf"; image_only_pdf(f, [[(72, 100, "a")], [(72, 100, "b")]])
    state = {"n": 0}
    def eng(png):
        state["n"] += 1
        return [L("fine text 100", 1, 1)] if state["n"] == 1 else []
    O.set_engine(eng)
    pp = parse_pdf(f, on_unreadable="mark")
    assert [p.method for p in pp] == ["ocr", "unreadable"]
    assert "page 2" in pp[1].error and pp[1].text == ""
    state["n"] = 0
    with pytest.raises(OCRError):                                   # default stays strict
        parse_pdf(f)


def test_all_errors_share_a_base_class():
    for c in (OCRUnavailableError, OCRFailedError, LowOCRConfidenceError):
        assert issubclass(c, OCRError)


# ---- numbers and tables ------------------------------------------------------------------------
@pytest.mark.parametrize("raw,fixed", [("1,2OO.OO", "1,200.00"), ("5,72,82,l00", "5,72,82,100"),
                                       ("665", "665"), ("Offer", "Offer"), ("Ol", "Ol"), ("to", "to"),
                                       ("(1O.5)", "(10.5)")])
def test_numeric_token_repair_never_touches_words(raw, fixed):
    assert O.fix_numeric_token(raw) == fixed


def test_rows_and_table_cells_from_boxes(tmp_path):
    f = tmp_path / "t.pdf"; image_only_pdf(f, [[(72, 100, "t")]])
    # header + two data rows laid out as columns; plus a prose line that is not a table
    O.set_engine(lambda png: [
        L("Particulars", 100, 100, 300, 120), L("FY2025", 600, 101, 700, 121), L("FY2024", 900, 100, 1000, 120),
        L("Revenue from operations", 100, 150, 400, 170), L("1,2OO.50", 600, 151, 700, 171), L("9OO.25", 900, 150, 1000, 170),
        L("Restated profit", 100, 200, 300, 220), L("(35.10)", 600, 200, 700, 220), L("12.00", 900, 201, 1000, 221),
        L("All figures in Rs. million", 100, 400, 500, 420)])
    pg = parse_pdf(f, with_tables=True)[0]
    assert pg.text.splitlines()[:3] == ["Particulars", "FY2025", "FY2024"]          # one cell per line, like a text layer
    assert "1,200.50" in pg.text and "900.25" in pg.text                           # digits repaired
    assert len(pg.tables) == 1
    assert pg.tables[0][1] == ["Revenue from operations", "1,200.50", "900.25"]
    assert pg.tables[0][2][1] == "(35.10)"


def test_ocr_text_feeds_the_text_row_extractor(tmp_path):
    from app.extract.text_rows import find_in_text_rows
    f = tmp_path / "t.pdf"; image_only_pdf(f, [[(72, 100, "t")]])
    O.set_engine(lambda png: [
        L("For the year ended March 31,", 100, 100, 500, 120), L("2025", 600, 101, 700, 121), L("2024", 900, 100, 1000, 120),
        L("Revenue from operations", 100, 150, 400, 170), L("1,2OO.50", 600, 151, 700, 171), L("900.25", 900, 150, 1000, 170)])
    pp = parse_pdf(f)
    assert pp[0].method == "ocr"
    hits = find_in_text_rows(pp, ["Revenue from operations"], "FY25")
    assert hits and hits[0]["page"] == 1 and str(hits[0]["value"]).startswith("1200.5")


# ---- pipeline / API surface the error -----------------------------------------------------------
def test_policy_verifier_reads_scanned_policy_via_ocr(tmp_path):
    from app.policy.verify import load_policy_text
    f = tmp_path / "policy.pdf"; image_only_pdf(f, [[(72, 100, "clause")]])
    O.set_engine(lambda png: [L("Clause 4.2 Minimum rating BBB", 1, 1)])
    assert "Minimum rating BBB" in load_policy_text(f)
    O.set_engine(lambda png: [])
    with pytest.raises(OCRFailedError):
        load_policy_text(f)


def test_pipeline_does_not_swallow_ocr_error(tmp_path):
    from app.pipeline import Case
    f = tmp_path / "scan.pdf"; image_only_pdf(f, [[(72, 100, "hello")]])
    O.set_engine(lambda png: [])
    c = Case("ocr-case", "mainboard", tmp_path / "case")
    c.registry.register(f, "rhp", "issuer")
    with pytest.raises(OCRFailedError):
        c.extract(None)


def test_api_returns_422_and_failed_job_for_unreadable_scan(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.api import main
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    H = {"X-User": "t", "X-Role": "analyst"}
    f = tmp_path / "scan.pdf"; image_only_pdf(f, [[(72, 100, "hello")]])
    O.set_engine(lambda png: [])
    cl = TestClient(main.app)
    assert cl.post("/cases?case_id=ocr1", headers=H).status_code == 200
    r = cl.post("/cases/ocr1/documents", data={"doc_type": "rhp", "source_owner": "issuer"},
                files={"file": ("scan.pdf", f.read_bytes())}, headers=H)
    assert r.status_code == 200, r.text
    r = cl.post("/cases/ocr1/extract", headers=H)
    assert r.status_code == 422 and "unreadable scanned page" in r.json()["detail"] and r.json()["page"] == 1
    from app.jobs import Job
    j = Job(); main._extract_job(main.case("ocr1"), j)
    assert j.state == "failed" and "unreadable scanned page" in j.error


# ---- real engine (skipped if RapidOCR is not installed) --------------------------------------
try:
    import rapidocr_onnxruntime  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False


@pytest.mark.skipif(not HAVE, reason="rapidocr-onnxruntime not installed")
def test_real_engine_reads_image_only_pdf_with_numbers_and_pages(tmp_path):
    f = tmp_path / "scan.pdf"
    image_only_pdf(f, [[(72, 100, "Price Band: Rs. 665 to Rs. 700 per Equity Share")],
                       [(72, 100, "Fresh Issue 1,200.00 crore"), (72, 140, "Post issue shares 5,72,82,100")]])
    pp = parse_pdf(f)
    assert [(p.page, p.method) for p in pp] == [(1, "ocr"), (2, "ocr")]
    assert all(p.ocr_confidence > 0.8 for p in pp)
    assert "665" in pp[0].text and "700" in pp[0].text
    assert "1,200.00" in pp[1].text and "5,72,82,100" in pp[1].text


@pytest.mark.skipif(not HAVE, reason="rapidocr-onnxruntime not installed")
def test_real_engine_rejects_unreadable_noise(tmp_path):
    import random
    random.seed(1)
    d = fitz.open(); p = d.new_page()
    pix = fitz.Pixmap(fitz.csGRAY, fitz.IRect(0, 0, 300, 300), False)
    pix.set_rect(pix.irect, (128,))
    buf = bytearray(pix.samples); 
    for i in range(len(buf)): buf[i] = random.randrange(256)
    noise = fitz.Pixmap(fitz.csGRAY, 300, 300, bytes(buf), False)
    p.insert_image(p.rect, stream=noise.tobytes("png"))
    f = tmp_path / "noise.pdf"; d.save(str(f)); d.close()
    with pytest.raises(OCRError):                                    # no text found or too low confidence, never "empty"
        parse_pdf(f)
