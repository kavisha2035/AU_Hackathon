"""Remaining audit gaps: plain-number policy display, no silent first-RHP pick, JSON comments,
productivity without a measured baseline, policy run as part of generation."""
import tempfile
from decimal import Decimal as D
from pathlib import Path

import fitz
import pytest
from fastapi.testclient import TestClient

from app.api import main
from app.audit.review import ReviewError, ReviewSession
from app.core.models import ExtractedField, Role, ValidationStatus as V
from app.policy import engine as pe
from app.benchmark import metrics as M
from app.pipeline import Case


def test_policy_limits_are_plain_numbers_not_scientific():
    r = pe.limit_check("INDUSTRY_GROUP_MAX", D("450000000"), D("40000000"), D("5E+8") , "A")
    assert r.threshold == "50cr" and "E" not in r.actual and "E" not in r.threshold
    assert pe.limit_check("X", None, D(1), D("1E+9"), "A").threshold == "100cr"
    assert pe.stop_loss(D(700)).actual == "665.00"                                   # ordinary decimals untouched


def _pdf(path, txt):
    d = fitz.open(); d.new_page().insert_text((72, 72), txt); d.save(str(path)); d.close()


def test_two_rhp_documents_are_refused_not_silently_first_picked(tmp_path):
    a, b = tmp_path / "a.pdf", tmp_path / "b.pdf"; _pdf(a, "first rhp"); _pdf(b, "second rhp different")
    c = Case("two", "mainboard", tmp_path / "c")
    c.registry.register(a, "rhp", "issuer"); c.registry.register(b, "rhp", "issuer")
    with pytest.raises(ReviewError, match="2 documents of type rhp"):
        c.extract(None)
    c.extract(None, rhp_doc_id="rhp-002")                  # explicit choice is allowed
    assert c.rhp_id == "rhp-002"


def test_api_rejects_extract_with_two_rhps(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    H = {"X-User": "t", "X-Role": "analyst"}; cl = TestClient(main.app)
    cl.post("/cases?case_id=t2", headers=H)
    for i in (1, 2):
        f = tmp_path / f"r{i}.pdf"; _pdf(f, f"rhp number {i} text")
        assert cl.post("/cases/t2/documents", data={"doc_type": "rhp", "source_owner": "issuer"},
                       files={"file": (f.name, f.read_bytes())}, headers=H).status_code == 200
    r = cl.post("/cases/t2/extract/start", headers=H)
    assert r.status_code == 409 and "2 documents of type rhp" in r.json()["detail"]


def test_comment_accepts_json_body_and_query(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    H = {"X-User": "t", "X-Role": "analyst"}; cl = TestClient(main.app)
    cl.post("/cases?case_id=cm", headers=H)
    c = main.CASES["cm"]; c.fields = [ExtractedField(name="pat", value=D(1), doc_id="d", page=1, status=V.VERIFIED)]
    c.session = ReviewSession("cm", c.fields, 1)
    assert cl.post("/cases/cm/fields/pat/comment", json={"text": "check p.9"}, headers=H).status_code == 200
    assert cl.post("/cases/cm/fields/pat/comment?text=old+style", headers=H).status_code == 200
    assert cl.post("/cases/cm/fields/pat/comment", json={"text": "  "}, headers=H).status_code == 400
    assert [x["text"] for x in c.session.comments] == ["check p.9", "old style"]


def test_productivity_placeholder_minutes_are_not_a_pass():
    r = M.productivity(480, 20, 60, unsourced=True)
    assert r.score is None and r.passed is None and "NOT MEASURED" in r.detail
    assert M.productivity(480, 20, 60).passed is True                                # a sourced baseline still scores


def test_demo_spec_reports_productivity_not_measured(tmp_path):
    from app.benchmark.run import run
    res = {r.criterion: r for r in run(Path("benchmark/demo/spec.yaml"), tmp_path)}
    assert res["productivity"].score is None


def test_generate_runs_policy_checks_so_compliance_is_not_left_empty(tmp_path):
    c = Case("pg", "mainboard", tmp_path / "c")
    c.fields = [ExtractedField(name="post_issue_shares", value=D(1000), doc_id="d", page=1, status=V.VERIFIED)]
    c.session = ReviewSession("pg", c.fields, 1)
    assert c.tests == []
    c.generate("ann")
    assert c.tests and all(t.status.value in ("manual_review", "pass", "fail", "conditional", "monitoring") for t in c.tests)
    assert any(e.action == "policy_run" for e in c.session.events)


def test_metrics_endpoint_exposes_status_and_lineage(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    H = {"X-User": "t", "X-Role": "analyst"}; cl = TestClient(main.app)
    cl.post("/cases?case_id=mt", headers=H)
    assert cl.get("/cases/mt/metrics", headers=H).json() == []                  # nothing extracted yet
    c = main.CASES["mt"]
    mk = lambda n, v, pg: ExtractedField(name=n, value=D(v), doc_id="rhp-001", page=pg, status=V.VERIFIED,
                                         period="FY26" if n.endswith("fy26") else None, period_months=12 if n.endswith("fy26") else None)
    c.fields = [mk("restated_pat_fy26", "300", 10), mk("post_issue_shares", "50000000", 5), mk("price_band_upper", "100", 1)]
    c.session = ReviewSession("mt", c.fields, 1)
    rows = {m["metric"]: m for m in cl.get("/cases/mt/metrics", headers=H).json()}
    assert rows["pe"]["status"] == "verified" and rows["pe"]["result"] is not None
    assert {f["field"]: f["page"] for f in rows["pe"]["lineage"]["pat"]["fields"]} == {"restated_pat_fy26": 10}
    assert rows["roe"]["status"] == "not_calculated" and "return_on_net_worth_pct_fy26" in rows["roe"]["reason"]
