import json
from decimal import Decimal as D
import pytest
from fastapi.testclient import TestClient
from app import store
from app.api import main
from app.audit.review import ReviewError, ReviewSession
from app.benchmark.run import unlocked
from app.core.access import Forbidden
from app.core.models import ExtractedField, Role, ValidationStatus as V
from app.policy.runner import load_rules
from tests.test_api import H, rhp


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    f = tmp_path / "rhp.pdf"; rhp(f)
    with TestClient(main.app) as c:
        yield c, f
    main.CASES.clear()


def make_case(c, f, cid="g1", **q):
    assert c.post(f"/cases?case_id={cid}" + "".join(f"&{k}={v}" for k, v in q.items()), headers=H("analyst")).status_code == 200
    c.post(f"/cases/{cid}/documents", data={"doc_type": "rhp", "source_owner": "issuer"},
           files={"file": ("rhp.pdf", f.read_bytes())}, headers=H("analyst"))
    assert c.post(f"/cases/{cid}/extract", headers=H("analyst")).status_code == 200


# ---- persistence ---------------------------------------------------------------------------
def test_case_survives_restart_exactly(api, tmp_path):
    c, f = api; make_case(c, f)
    c.put("/cases/g1/exposure", json={"issuer_existing": "1234.5000", "issuer_limit": "5000"}, headers=H("reviewer"))
    c.put("/cases/g1/scenarios", json=[{"name": "A", "amount": "40000000"}], headers=H("reviewer"))
    c.put("/cases/g1/ratings", json=[{"grade": "BBB-", "outlook": "Stable", "entity": "issuer"}], headers=H("reviewer"))
    r = c.post("/cases/g1/fields/price_band_upper/correct", headers=H("reviewer"),
               json={"value": "700", "reason": "ad p1", "doc_id": "rhp-001", "page": 1})
    assert r.status_code == 200
    before = (c.get("/cases/g1/fields", headers=H("approver")).json(), c.get("/cases/g1/audit", headers=H("approver")).json())
    ex = main.CASES["g1"].exposure
    main.CASES.clear()                                              # simulate a process restart
    with TestClient(main.app) as c2:
        assert "g1" in main.CASES
        after = (c2.get("/cases/g1/fields", headers=H("approver")).json(), c2.get("/cases/g1/audit", headers=H("approver")).json())
        assert after == before
        k = main.CASES["g1"]
        assert k.exposure == ex and isinstance(k.exposure.issuer_existing, D) and k.exposure.issuer_existing == D("1234.5000")
        assert k.scenarios[0].amount == D("40000000") and k.ratings[0].grade == "BBB-"
        assert k.rhp_id == "rhp-001" and k.registry.docs                    # registry rebuilt from its own file
        assert c2.post("/cases/g1/policy/run", headers=H("reviewer")).status_code == 200   # still usable
        assert c2.get("/cases/g1/versions", headers=H("reviewer")).json()["current"] == 1


def test_loader_refuses_classes_outside_app(tmp_path):
    with pytest.raises(ValueError):
        store.dec({"$o": "os:system", "v": {}})
    with pytest.raises(ValueError):
        store.dec({"$m": "pydantic:BaseModel", "v": {}})


def test_one_corrupt_case_does_not_block_others(tmp_path, capsys):
    from app.pipeline import Case
    good = Case("ok", "mainboard", tmp_path / "ok"); store.save_case(good)
    (tmp_path / "bad").mkdir(); (tmp_path / "bad" / "state.json").write_text("{nope", encoding="utf-8")
    got = store.load_all(tmp_path)
    assert list(got) == ["ok"] and "could not load" in capsys.readouterr().out


# ---- audit role --------------------------------------------------------------------------
def test_audit_records_role_used(api):
    c, f = api; make_case(c, f)
    c.post("/cases/g1/fields/price_band_upper/comment", params={"text": "hi"}, headers=H("analyst"))
    c.post("/cases/g1/fields/price_band_upper/correct", headers=H("approver"),
           json={"value": "700", "reason": "ad", "doc_id": "rhp-001", "page": 1})
    rows = c.get("/cases/g1/audit", headers=H("approver")).json()
    by = {r["action"]: r["role"] for r in rows}
    assert by["comment"] == "analyst" and by["correct"] == "approver"


# ---- multi-approver ----------------------------------------------------------------------
def sess(n):
    f = ExtractedField(name="x", value=D(1), doc_id="d", page=1, status=V.VERIFIED)
    return ReviewSession("c", [f], required_approvals=n)


def test_two_signoffs_needed_and_must_be_different_people():
    s = sess(2)
    s.approve("ann", Role.APPROVER)
    assert s.status == "draft" and s.signoffs[1][0]["by"] == "ann"
    with pytest.raises(ReviewError, match="already signed"):
        s.approve("ann", Role.APPROVER)
    ev = s.approve("bob", Role.APPROVER)
    assert s.status == "approved" and s.approvals[1]["signed_by"] == ["ann", "bob"] and ev.role == "approver"
    with pytest.raises(Forbidden):
        sess(2).approve("eve", Role.REVIEWER)


def test_change_after_partial_signoff_resets_signoffs():
    s = sess(2); s.approve("ann", Role.APPROVER)
    s.correct("x", D(2), "rev", Role.REVIEWER, "typo")
    assert s.signoffs[1] == [] and any(e.action == "signoffs_reset" for e in s.events)
    s.approve("ann", Role.APPROVER); s.approve("bob", Role.APPROVER)
    assert s.status == "approved"


def test_single_approver_default_unchanged():
    s = sess(1); s.approve("ann", Role.APPROVER); assert s.status == "approved"


def test_api_approvals_required_validated(api):
    c, f = api
    assert c.post("/cases?case_id=z&approvals_required=0", headers=H("analyst")).status_code == 400
    assert c.post("/cases?case_id=z&approvals_required=2", headers=H("analyst")).json()["approvals_required"] == 2


# ---- masking of values derived from confidential inputs -----------------------------------------
def test_exposure_derived_results_masked_and_downloads_gated(api, monkeypatch):
    c, f = api; make_case(c, f)
    monkeypatch.setattr("app.pipeline.load_rules", lambda: unlocked(load_rules()))
    c.put("/cases/g1/exposure", headers=H("reviewer"), json={"issuer_existing": "111", "issuer_limit": "999",
          "annual_ipo_existing": "222", "annual_ipo_limit": "888", "capmkt_existing": "333", "capmkt_limit": "777"})
    c.put("/cases/g1/scenarios", json=[{"name": "A", "amount": "50"}], headers=H("reviewer"))
    seen = {}
    for role in ("analyst", "reviewer", "approver"):
        tests = c.post("/cases/g1/policy/run", headers=H(role)).json()["tests"]
        lim = [t for t in tests if t["rule_id"] in ("ISSUER_LIMIT", "ANNUAL_IPO_LIMIT", "CAPMKT_EXPOSURE_LIMIT")]
        assert len(lim) == 3 and all(t["actual"] for t in lim)
        seen[role] = json.dumps(tests) + json.dumps(c.get("/cases/g1/exceptions", headers=H(role)).json())
    for role in ("analyst", "reviewer"):                       # neither has CONFIDENTIAL clearance
        assert "headroom=" not in seen[role] and "***MASKED***" in seen[role]
        for secret in ("999", "888", "777", "util="):
            assert secret not in seen[role], (role, secret)
    assert "headroom=" in seen["approver"]                     # cleared role still sees the real figures
    tests = c.post("/cases/g1/policy/run", headers=H("analyst")).json()["tests"]
    assert all(t["status"] for t in tests)                      # outcome stays visible; only the figures are masked
    assert c.post("/cases/g1/generate", headers=H("approver")).status_code == 200
    assert c.get("/cases/g1/outputs/IPO_Working.xlsx", headers=H("analyst")).status_code == 403
    assert c.get("/cases/g1/outputs/Audit_Log.csv", headers=H("reviewer")).status_code == 403
    assert c.get("/cases/g1/outputs/IPO_Working.xlsx", headers=H("approver")).status_code == 200


def test_downloads_open_when_case_has_no_confidential_data(api):
    c, f = api; make_case(c, f)
    assert c.post("/cases/g1/generate", headers=H("reviewer")).status_code == 200
    assert c.get("/cases/g1/outputs/IC_Note.docx", headers=H("analyst")).status_code == 200


# ---- input endpoints -------------------------------------------------------------------------
def test_input_endpoints_validate_and_enforce_roles(api):
    c, f = api; make_case(c, f)
    assert c.put("/cases/g1/exposure", json={"issuer_limit": "1"}, headers=H("analyst")).status_code == 403
    assert c.put("/cases/g1/exposure", json={"issuer_limit": "-1"}, headers=H("reviewer")).status_code == 400
    r = c.put("/cases/g1/exposure", json={"issuer_limit": "1"}, headers=H("reviewer"))
    assert r.json() == {"entered": 1} and "1" not in json.dumps({k: v for k, v in r.json().items() if k != "entered"})
    assert c.put("/cases/g1/ratings", json=[{"grade": "A", "outlook": "x", "entity": "bank"}], headers=H("reviewer")).status_code == 400
    assert c.put("/cases/g1/ratings", json=[{"grade": "BBB-", "outlook": "Stable", "entity": "facility"}], headers=H("reviewer")).status_code == 200
    bad = {"allocations": [{"investor": "a", "category": "alien", "shares": "1", "amount": "1"}]}
    assert c.put("/cases/g1/anchor", json=bad, headers=H("reviewer")).status_code == 400
    over = {"allocations": [{"investor": "a", "category": "foreign", "shares": "10", "amount": "1", "shares_30d": "8", "shares_90d": "8"}]}
    assert c.put("/cases/g1/anchor", json=over, headers=H("reviewer")).status_code == 400
    ok = {"allocations": [{"investor": "a", "category": "foreign", "shares": "10", "amount": "100", "shares_30d": "5"}], "qib_shares": "50"}
    assert c.put("/cases/g1/anchor", json=ok, headers=H("reviewer")).status_code == 200
    assert main.CASES["g1"].anchor_allocs[0].shares == D(10) and main.CASES["g1"].qib_shares == D(50)
