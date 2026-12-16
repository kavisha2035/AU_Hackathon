"""Policy checksum / version tracking and clause-reference verification.
The policy texts below are SYNTHETIC fixtures that exist only to exercise the verifier; they are not the bank's policy and
no clause number here is used anywhere outside these tests."""
import copy
import hashlib
from decimal import Decimal as D

import pytest
import yaml
from openpyxl import load_workbook

from app.core.models import CheckStatus as S
from app.generate.working import write_working
from app.policy import engine as pe
from app.policy.runner import Exposure, IPOInputs, Scenario, load_rules, policy_info, run_all
from app.policy.verify import apply_report, check_rule, is_unresolved, load_policy_text, main, verify_rules, _norm

POLICY = """SYNTHETIC TEST POLICY v9
Section ZZ-1  Eligibility
ZZ-1.2  The issuer's post-issue market capitalisation shall be not less than INR 2,000 crore.
ZZ-1.3  Free float after listing must be at least 10 percent.
"""


@pytest.fixture
def pol(tmp_path):
    p = tmp_path / "policy.txt"; p.write_text(POLICY, encoding="utf-8"); return p


def rule(**kw):
    base = {"rule_id": "MIN_MCAP", "clause": "ZZ-1.2", "metric": "m", "threshold": 2000, "verified": False,
            "quote": "post-issue market capitalisation shall be not less than INR 2,000 crore"}
    base.update(kw); return base


def test_real_rules_file_invents_nothing():
    cfg = load_rules()
    # encoded from the supplied (redacted, scanned) extract: it states no version or effective date, so none is recorded
    assert cfg["policy_version"] is None and cfg["effective_date"] is None
    assert cfg["policy_document"] == "Equity_Investments_IPO_Extract.pdf" and cfg["policy_checksum"].startswith("sha256:")
    done = {r["rule_id"] for r in cfg["rules"] if r["verified"]}
    assert done == {r["rule_id"] for r in cfg["rules"] if not is_unresolved(r["clause"])} and len(done) == 6
    assert all(r.get("quote") for r in cfg["rules"] if r["verified"])
    # the lines for these rules are blacked out in the redacted extract: nothing may be invented for them
    assert {"FREE_FLOAT_MIN", "ISSUER_LIMIT", "ANNUAL_IPO_LIMIT", "CAPMKT_EXPOSURE_LIMIT", "RBI_DEFAULTER"} == \
        {r["rule_id"] for r in cfg["rules"] if is_unresolved(r["clause"]) and not r["verified"]}
    assert {"ISSUER_LIMIT", "ANNUAL_IPO_LIMIT", "CAPMKT_EXPOSURE_LIMIT"} <= {r["rule_id"] for r in cfg["rules"]}


def test_checksum_is_sha256_of_the_file_bytes(pol):
    rep = verify_rules({"rules": [rule()]}, pol)
    assert rep["policy_checksum"] == "sha256:" + hashlib.sha256(pol.read_bytes()).hexdigest()


def test_rule_verifies_only_with_clause_quote_and_threshold_in_the_text(pol):
    t = _norm(load_policy_text(pol))
    assert check_rule(rule(), t)["ok"]
    assert check_rule(rule(quote="Post-Issue  market\ncapitalisation shall be not less than INR 2,000 crore"), t)["ok"]   # whitespace/case
    assert "TBD" in check_rule(rule(clause="TBD"), t)["reason"]
    assert "quote" in check_rule(rule(quote=""), t)["reason"]
    assert "not found" in check_rule(rule(quote="shall be not less than INR 5,000 crore"), t)["reason"]
    assert "clause label" in check_rule(rule(clause="ZZ-9.9"), t)["reason"]          # real quote, wrong clause number
    assert "threshold" in check_rule(rule(threshold=1000), t)["reason"]             # threshold not in the quoted words
    assert check_rule(rule(clause="ZZ-1.3", quote="must be at least 10 percent", threshold=10), t)["ok"]
    assert check_rule(rule(clause="ZZ-1.3", quote="must be at least 10 percent", threshold=1), t)["ok"] is False


def test_clause_must_sit_next_to_the_quote_not_elsewhere(pol, tmp_path):
    far = tmp_path / "far.txt"; far.write_text("ZZ-1.2 intro\n" + "filler " * 400 + "\nthe issuer's post-issue market capitalisation shall be not less than INR 2,000 crore", encoding="utf-8")
    assert not check_rule(rule(), _norm(load_policy_text(far)))["ok"]


def test_apply_report_sets_verified_checksum_and_never_edits_clause_or_threshold(pol):
    cfg = {"rules": [rule(), rule(rule_id="FREE_FLOAT_MIN", clause="TBD", threshold=10, quote="")], "policy_checksum": None}
    new = apply_report(cfg, verify_rules(cfg, pol), "v9", "2026-01-01")
    assert [r["verified"] for r in new["rules"]] == [True, False]
    assert new["policy_version"] == "v9" and new["effective_date"] == "2026-01-01" and new["policy_checksum"].startswith("sha256:")
    assert [(r["clause"], r["threshold"]) for r in new["rules"]] == [(r["clause"], r["threshold"]) for r in cfg["rules"]]
    assert cfg["rules"][0]["verified"] is False                                      # input not mutated
    stale = {"rules": [rule(verified=True, quote="not in policy at all")]}
    assert apply_report(stale, verify_rules(stale, pol))["rules"][0]["verified"] is False   # a once-verified rule is withdrawn


def test_cli_exit_code_and_write(pol, tmp_path, capsys):
    rules = tmp_path / "r.yaml"; rules.write_text(yaml.safe_dump({"rules": [rule()]}), encoding="utf-8")
    out = tmp_path / "out.yaml"
    assert main(["--policy", str(pol), "--rules", str(rules), "--version", "v9", "--write", str(out)]) == 0
    got = yaml.safe_load(out.read_text(encoding="utf-8"))
    assert got["rules"][0]["verified"] is True and got["policy_version"] == "v9"
    bad = tmp_path / "bad.yaml"; bad.write_text(yaml.safe_dump({"rules": [rule(clause="TBD")]}), encoding="utf-8")
    assert main(["--policy", str(pol), "--rules", str(bad)]) == 1


def test_unreadable_policy_is_rejected(tmp_path):
    e = tmp_path / "empty.txt"; e.write_text("   ", encoding="utf-8")
    with pytest.raises(ValueError):
        load_policy_text(e)


def test_lock_requires_a_real_clause_even_if_flagged_verified():
    with pytest.raises(pe.PolicyBlocked, match="clause reference missing"):
        pe.assert_policy_ok("c", "c", [{"rule_id": "X", "verified": True, "clause": "TBD"}])
    pe.assert_policy_ok("c", "c", [{"rule_id": "X", "verified": True, "clause": "ZZ-1.2"}])      # all conditions met
    with pytest.raises(pe.PolicyBlocked, match="checksum"):
        pe.assert_policy_ok("c", "other", [{"rule_id": "X", "verified": True, "clause": "ZZ-1.2"}])


def _inputs():
    return IPOInputs(D(600), D(650), D("5.7e7"), D("1.2e7"), [D(1), D(2), D(3)], [])


def test_run_all_stays_blocked_with_tbd_clauses_and_shows_TBD():
    cfg = load_rules()
    for r in cfg["rules"]: r["verified"] = True; r["clause"] = "TBD"; r.pop("clause_ref", None)   # even "verified" + matching checksum, TBD clauses block
    cfg["policy_checksum"] = "sha256:abc"
    t, why = run_all(_inputs(), [Scenario("A", D("4e7"))], Exposure(D(0), D(0), D(0), D(0), D(1e9), D(1e9), D(1e9)), cfg, "sha256:abc")
    assert why and "clause reference missing" in why
    assert all(x.status == S.NOT_VERIFIABLE and x.clause == "TBD" for x in t)       # redacted clause: no pass/fail


def test_policy_info_reports_version_lock_state():
    cfg = load_rules()
    i = policy_info(cfg, "sha256:x")
    assert i["checksum_match"] is False and i["rules_verified"] == 6 and i["clauses_resolved"] == 6
    assert i["rules_total"] == len(cfg["rules"]) and "FREE_FLOAT_MIN" in i["unresolved_rules"] and "MIN_MCAP" not in i["unresolved_rules"]
    c2 = copy.deepcopy(cfg); c2["policy_checksum"] = "sha256:x"; c2["policy_version"] = "v9"
    assert policy_info(c2, "sha256:x")["checksum_match"] is True and policy_info(c2, "sha256:x")["policy_version"] == "v9"
    assert policy_info(c2, None)["checksum_match"] is False


def test_workbook_policy_sheet_records_the_version_lock(tmp_path):
    info = policy_info(load_rules(), None)
    p = tmp_path / "w.xlsx"
    write_working(p, [], {}, [], {}, [], None, [], policy_info=info)
    ws = load_workbook(p)["Policy"]
    rows = [[c for c in r if c is not None] for r in ws.iter_rows(values_only=True)]
    flat = {r[0]: r[1] for r in rows if len(r) >= 2}
    assert flat["policy version"] == "not recorded" and flat["checksums match"] is False
    assert flat["rules verified"] == 6 and flat["clause references supplied"] == 6
    assert any(r and r[0] == "clause TBD for" and "FREE_FLOAT_MIN" in r[1] for r in rows)


def test_pdf_and_docx_policy_text_are_read(tmp_path):
    import fitz
    from docx import Document
    pdf = tmp_path / "p.pdf"; d = fitz.open(); d.new_page().insert_text((72, 72), "ZZ-1.2 synthetic clause text"); d.save(str(pdf))
    assert "ZZ-1.2" in load_policy_text(pdf)
    dx = tmp_path / "p.docx"; doc = Document(); doc.add_paragraph("ZZ-1.3 synthetic"); doc.save(str(dx))
    assert "ZZ-1.3" in load_policy_text(dx)


def test_policy_run_exposes_version_lock(tmp_path):
    from app.pipeline import Case
    c = Case("pv", "mainboard", tmp_path)
    c.fields = []
    tests = c.run_policy()
    assert c.policy_blocked and c.policy_info["clauses_resolved"] == 6 and c.policy_info["checksum_match"] is False
    assert all(t.status == S.MANUAL_REVIEW for t in tests)                    # no policy document uploaded: nothing concluded
    assert any(t.rule_id == "FREE_FLOAT_MIN" and t.clause == "TBD" for t in tests)


def test_api_policy_run_includes_policy_block(tmp_path, monkeypatch):
    import fitz
    from fastapi.testclient import TestClient
    from app.api import main
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    H = lambda role: {"X-User": "t", "X-Role": role}
    f = tmp_path / "rhp.pdf"; d = fitz.open()
    for title in ("Basic Terms of the Offer", "Capital Structure"):
        d.new_page().insert_text((72, 72), title + " " + "x" * 80)
    d.set_toc([[1, "Basic Terms of the Offer", 1], [1, "Capital Structure", 2]]); d.save(str(f))
    c = TestClient(main.app); c.post("/cases?case_id=p1", headers=H("analyst"))
    c.post("/cases/p1/documents", data={"doc_type": "rhp", "source_owner": "issuer"}, files={"file": ("rhp.pdf", f.read_bytes())}, headers=H("analyst"))
    assert c.post("/cases/p1/extract", headers=H("analyst")).status_code == 200
    r = c.post("/cases/p1/policy/run", headers=H("analyst")).json()
    assert r["blocked"] and r["policy"]["rules_verified"] == 6 and r["policy"]["unresolved_rules"]
    ev = [e for e in main.live("p1").session.events if e.action == "policy_run"]
    assert ev and "verified=6/" in ev[-1].after and ev[-1].actor == "system"


def test_generated_workbook_carries_policy_lock_and_registry_even_if_policy_not_run(tmp_path, monkeypatch):
    import fitz
    from fastapi.testclient import TestClient
    from app.api import main
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    H = lambda role: {"X-User": "t", "X-Role": role}
    f = tmp_path / "rhp.pdf"; d = fitz.open()
    for title in ("Basic Terms of the Offer", "Capital Structure"):
        d.new_page().insert_text((72, 72), title + " " + "x" * 80)
    d.set_toc([[1, "Basic Terms of the Offer", 1], [1, "Capital Structure", 2]]); d.save(str(f))
    c = TestClient(main.app); c.post("/cases?case_id=g1", headers=H("analyst"))
    c.post("/cases/g1/documents", data={"doc_type": "rhp", "source_owner": "issuer"}, files={"file": ("rhp.pdf", f.read_bytes())}, headers=H("analyst"))
    c.post("/cases/g1/extract", headers=H("analyst"))
    assert c.post("/cases/g1/generate", headers=H("reviewer")).status_code == 200
    x = tmp_path / "w.xlsx"; x.write_bytes(c.get("/cases/g1/outputs/IPO_Working.xlsx", headers=H("reviewer")).content)
    wb = load_workbook(x)
    flat = {r[0]: r[1] for r in wb["Policy"].iter_rows(values_only=True) if r and r[0] and len(r) > 1}
    assert flat["policy version"] == "not recorded" and flat["rules verified"] == 6 and flat["clause references supplied"] == 6
    docs = [r for r in wb["Documents"].iter_rows(min_row=2, values_only=True) if r[0] == "rhp-001"]
    assert docs and docs[0][6].startswith("sha256:") and docs[0][7]
