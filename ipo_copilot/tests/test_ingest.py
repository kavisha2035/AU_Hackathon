from datetime import datetime, timedelta, timezone
import fitz, pytest
from app.core.models import Confidentiality
from app.ingest.registry import Registry
from app.ingest.parse import parse_pdf, toc, render_page_png


def make_pdf(path, pages):
    d = fitz.open()
    for t in pages:
        p = d.new_page()
        if t: p.insert_text((72, 72), t)
    d.set_toc([[1, "Capital Structure", 2]]) if len(pages) > 1 else None
    d.save(str(path)); d.close()


def test_registry(tmp_path):
    f = tmp_path / "a.pdf"; make_pdf(f, ["x" * 60])
    r = Registry(tmp_path / "store")
    d = r.register(f, "rhp", "issuer")
    assert d.checksum.startswith("sha256:") and r.llm_allowed(d.doc_id)
    assert r.register(f, "rhp", "issuer").doc_id == d.doc_id   # idempotent
    p = r.register(f, "policy_extract", "bank")
    assert p.confidentiality == Confidentiality.CONFIDENTIAL and not r.llm_allowed(p.doc_id)
    assert r.register(f, "market_snapshot", "nse").retrieved_at is None     # optional; the exception report says "not stated"
    assert len(Registry(tmp_path / "store").docs) == 3          # persisted


def test_stale(tmp_path):
    f = tmp_path / "s.txt"; f.write_text("snap")
    r = Registry(tmp_path / "store")
    old = datetime.now(timezone.utc) - timedelta(hours=30)
    d = r.register(f, "market_snapshot", "nse", retrieved_at=old)
    assert r.stale(d.doc_id) and not r.stale(d.doc_id, max_age_h=48)


def test_parse_text_scan_toc(tmp_path):
    f = tmp_path / "p.pdf"
    make_pdf(f, ["Post issue shares 5,72,82,100 in the capital structure", ""])
    pp = parse_pdf(f)
    assert pp[0].method == "text" and "5,72,82,100" in pp[0].text
    assert pp[1].method == "blank" and pp[1].text == ""         # verified-empty page, recorded as blank (not silently empty)
    assert toc(f) == [(1, "Capital Structure", 2)]
    assert render_page_png(f, 1)[:4] == b"\x89PNG"
    assert [p.page for p in parse_pdf(f, pages=[1])] == [1]
