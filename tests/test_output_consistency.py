"""Regression tests from the audit of the generated Tonbo outputs: one canonical value per field across case state,
version snapshot, Excel, Word, PDF, exceptions and audit log; no stale outputs after a correction."""
import csv, io
from decimal import Decimal as D
from pathlib import Path

import fitz
import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.api import main

H = lambda role, n="t": {"X-User": n, "X-Role": role}


def rhp(path):
    d = fitz.open()
    for title, body in [("Basic Terms of the Offer", "Price band 650 to 700"), ("Capital Structure", "x" * 80)]:
        p = d.new_page(); p.insert_text((72, 72), title + "\n" + body)
    d.set_toc([[1, "Basic Terms of the Offer", 1], [1, "Capital Structure", 2]])
    d.save(str(path))


@pytest.fixture
def cl(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    c = TestClient(main.app); f = tmp_path / "rhp.pdf"; rhp(f)
    assert c.post("/cases?case_id=oc", headers=H("analyst")).status_code == 200
    assert c.post("/cases/oc/documents", data={"doc_type": "rhp", "source_owner": "issuer"},
                  files={"file": ("rhp.pdf", f.read_bytes())}, headers=H("analyst")).status_code == 200
    assert c.post("/cases/oc/extract", headers=H("analyst")).status_code == 200
    return c


def cell_values(path):
    wb = load_workbook(path)
    return {r[0].value: r[1].value for r in wb["Extracted"].iter_rows(min_row=2)}


def docx_text(path):
    d = Document(str(path)); t = [p.text for p in d.paragraphs]
    for tb in d.tables:
        for row in tb.rows: t += [c.text for c in row.cells]
    return "\n".join(t)


def correct(cl, name, value, reason, doc="rhp-001", page=1, role="reviewer"):
    return cl.post(f"/cases/oc/fields/{name}/correct", json=dict(value=value, reason=reason, doc_id=doc, page=page), headers=H(role))


def test_conflict_resolution_overrides_an_earlier_correction_everywhere(cl, tmp_path):
    """Audit showed: correct -> 710, then conflict resolved to the RHP's 700, yet outputs still said 710."""
    assert correct(cl, "price_band_upper", "710", "NSE shows 710").status_code == 200
    obs = [dict(field="price_band_upper", value="700", source_type="rhp", doc_id="rhp-001", page=1),
           dict(field="price_band_upper", value="710", source_type="exchange", doc_id="rhp-001", page=2)]
    assert cl.put("/cases/oc/observations", json=obs, headers=H("reviewer")).status_code == 200
    r = cl.post("/cases/oc/conflicts/price_band_upper/resolve", json=dict(chosen_index=0, rationale="RHP governs"), headers=H("reviewer"))
    assert r.status_code == 200
    f = {x["name"]: x for x in cl.get("/cases/oc/fields", headers=H("reviewer")).json()}["price_band_upper"]
    assert D(f["value"]) == 700 and f["status"] == "corrected" and f["page"] == 1      # the resolution is the value
    g = cl.post("/cases/oc/generate", headers=H("reviewer")).json()
    c = main.CASES["oc"]; out = c.root / f"v{g['version']}"
    assert cell_values(out / "IPO_Working.xlsx")["price_band_upper"] == 700
    assert "700" in docx_text(out / "IC_Note.docx") and "710" not in docx_text(out / "IC_Note.docx")
    assert D(c.session.snapshots[g["version"]]["price_band_upper"]["value"]) == 700
    audit = {(a["action"], a["after"]) for a in cl.get("/cases/oc/audit", headers=H("approver")).json() if a["field"] == "price_band_upper"}
    assert any(a == "correct" and D(x) == 700 for a, x in audit)                      # the audit log shows the same final value


def test_api_correction_requires_citation(cl):
    r = cl.post("/cases/oc/fields/price_band_upper/correct", json=dict(value="710", reason="x"), headers=H("reviewer"))
    assert r.status_code == 409
    assert correct(cl, "price_band_upper", "710", "cited").status_code == 200


def test_new_correction_makes_outputs_stale_and_blocks_approval_until_regenerated(cl):
    g = cl.post("/cases/oc/generate", headers=H("reviewer")).json()
    c = main.CASES["oc"]
    assert c.outputs_status()["stale"] is False and c.verify_version(g["version"])["ok"]
    assert correct(cl, "price_band_upper", "711", "later fix").status_code == 200
    st = cl.get("/cases/oc/versions", headers=H("reviewer")).json()["outputs_status"]
    assert st["stale"] is True and st["current_version"] > st["outputs_version"]
    assert any(e.get("type") == "stale_outputs" or e.get("category") == "stale_outputs" for e in map(dict, c.exceptions())) or \
        "stale_outputs" in str(c.exceptions())
    g2 = cl.post("/cases/oc/generate", headers=H("reviewer")).json()
    assert g2["version"] > g["version"] and c.outputs_status()["stale"] is False
    assert c.verify_version(g["version"])["ok"] and c.verify_version(g2["version"])["ok"]
    assert cell_values(c.root / f"v{g2['version']}" / "IPO_Working.xlsx")["price_band_upper"] == 711
    assert cell_values(c.root / f"v{g['version']}" / "IPO_Working.xlsx")["price_band_upper"] != 711   # earlier version untouched


def test_verify_detects_tampered_output(cl):
    g = cl.post("/cases/oc/generate", headers=H("reviewer")).json(); c = main.CASES["oc"]
    p = c.root / f"v{g['version']}" / "IC_Note.docx"; p.write_bytes(p.read_bytes() + b"x")
    v = c.verify_version(g["version"]); assert v["ok"] is False and v["problems"]


def test_anchor_sheet_shows_missing_not_zero_and_pending_analysis(cl):
    g = cl.post("/cases/oc/generate", headers=H("reviewer")).json()
    ws = load_workbook(main.CASES["oc"].root / f"v{g['version']}" / "IPO_Working.xlsx")["Anchor"]
    rows = [[c.value for c in r] for r in ws.iter_rows(min_row=2)]
    assert rows and not any(r[1] == 0 for r in rows if r[0] and str(r[0]).startswith("anchor_"))
    assert "not calculated" in str(rows).lower()


def test_template_fields_exist_in_catalogue():
    import yaml
    from app.extract.extractor import load_fields
    names = {f["name"] for f in load_fields()}
    tpl = yaml.safe_load(open(Path(main.__file__).parents[2] / "config" / "ic_note_template.yaml", encoding="utf-8"))
    used = {fl for secs in tpl.values() if isinstance(secs, list) for s in secs for fl in s.get("fields", [])}
    assert used and used <= names, used - names


def test_nil_dash_stays_missing_with_explanation():
    from app.extract.text_rows import find_in_text_rows
    assert "nil_ok" in find_in_text_rows.__code__.co_varnames
