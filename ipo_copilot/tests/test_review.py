import csv
from decimal import Decimal as D
import pytest
from app.audit.review import ReviewError, ReviewSession
from app.core.access import Forbidden
from app.core.models import Confidentiality as C, ExtractedField, Role as R, ValidationStatus as V


def mk():
    return ReviewSession("tonbo", [
        ExtractedField(name="pat", value=D(100), doc_id="rhp-001", page=9, status=V.LOW_CONFIDENCE, confidence=.7),
        ExtractedField(name="existing_exposure", value=D(45), doc_id="exp-001", page=1, status=V.VERIFIED,
                       confidentiality=C.CONFIDENTIAL),
        ExtractedField(name="pledge", value=None, status=V.MISSING)])


def test_correct_needs_reason_and_never_overwrites_source():
    s = mk()
    with pytest.raises(ReviewError):
        s.correct("pat", D(110), "rev", R.REVIEWER, " ")
    e = s.correct("pat", D(110), "rev", R.REVIEWER, "typo in table")
    assert s.original("pat").value == D(100) and s.effective("pat").value == D(110)
    assert s.effective("pat").status == V.CORRECTED and (e.before, e.after) == ("100", "110")


def test_permissions_and_clearance():
    s = mk()
    with pytest.raises(Forbidden): s.correct("pat", D(1), "a", R.ANALYST, "x")
    with pytest.raises(Forbidden): s.approve("a", R.REVIEWER)
    s.comment("pat", "a", R.ANALYST, "check p.9")
    with pytest.raises(Forbidden): s.comment("existing_exposure", "a", R.ANALYST, "peek")
    assert s.view("existing_exposure", R.ANALYST).value == "***MASKED***"
    assert s.view("existing_exposure", R.APPROVER).value == D(45)
    with pytest.raises(ReviewError): s.accept("pledge", "rev", R.REVIEWER)    # nothing to accept


def test_approve_blocked_then_versioning_and_diff(tmp_path):
    s = mk()
    with pytest.raises(ReviewError):
        s.approve("boss", R.APPROVER, [{"status": "open", "severity": "critical"}])
    s.approve("boss", R.APPROVER, [])
    assert s.status == "approved" and s.version == 1 and 1 in s.snapshots
    s.correct("pat", D(110), "rev", R.REVIEWER, "restated figure")             # change after approval
    assert s.version == 2 and s.status == "draft"
    s.regenerate("rev")
    assert s.diff(1, 2) == [dict(field="pat", v_from=1, before="100", v_to=2, after="110")]
    s.approve("boss", R.APPROVER, [])
    assert s.approvals.keys() == {1, 2}

    p = tmp_path / "audit.csv"; s.export_audit(p, R.REVIEWER)
    rows = list(csv.DictReader(open(p, encoding="utf-8")))
    c = next(r for r in rows if r["action"] == "correct")
    assert (c["source_file"], c["page_section"], c["original_value"], c["before"], c["after"],
            c["reviewer"], c["rationale"], c["version"]) == ("rhp-001", "9", "100", "100", "110", "rev", "restated figure", "2")
    with pytest.raises(Forbidden): s.export_audit(p, R.ANALYST)


def test_citation_rules():
    s = mk()
    s.correct("pat", D(110), "rev", R.REVIEWER, "typo")                    # already sourced (rhp-001 p9): no citation needed
    assert s.needs_citation("pledge") and not s.needs_citation("pat")
    with pytest.raises(ReviewError, match="cite a document and page"):
        s.correct("pledge", "none", "rev", R.REVIEWER, "checked RHP")
    with pytest.raises(ReviewError, match="both a document and a page"):
        s.correct("pledge", "none", "rev", R.REVIEWER, "r", {"doc_id": "rhp-001"})
    e = s.correct("pledge", "none", "rev", R.REVIEWER, "checked RHP", {"doc_id": "rhp-001", "page": 120, "verified": False})
    f = s.effective("pledge")
    assert (f.doc_id, f.page, f.confidence) == ("rhp-001", 120, 0.4) and "value not found" in e.reason
    assert s.original("pledge").doc_id is None                              # source record untouched
    assert [r for r in s.audit_rows(R.APPROVER) if r["field"] == "pledge"][0]["source_file"] == "rhp-001"
