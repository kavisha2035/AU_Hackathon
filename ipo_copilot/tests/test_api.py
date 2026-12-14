from app.extract.extractor import load_fields
import fitz
from fastapi.testclient import TestClient
from app.api import main

H = lambda role: {"X-User": "t", "X-Role": role}


def rhp(path):
    d = fitz.open()
    for title, body in [("Basic Terms of the Offer", "Price band 650 to 700"), ("Capital Structure", "x" * 80)]:
        p = d.new_page(); p.insert_text((72, 72), title + "\n" + body)
    d.set_toc([[1, "Basic Terms of the Offer", 1], [1, "Capital Structure", 2]])
    d.save(str(path))


def test_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    c = TestClient(main.app); f = tmp_path / "rhp.pdf"; rhp(f)
    assert c.post("/cases?case_id=t1", headers=H("analyst")).status_code == 200
    assert c.post("/cases/t1/extract", headers=H("analyst")).status_code == 400          # no RHP yet
    r = c.post("/cases/t1/documents", data={"doc_type": "rhp", "source_owner": "issuer"},
               files={"file": ("rhp.pdf", f.read_bytes())}, headers=H("analyst"))
    assert r.status_code == 200 and r.json()["checksum"].startswith("sha256:")
    assert c.post("/cases/t1/documents", data={"doc_type": "market_snapshot", "source_owner": "nse"},
                  files={"file": ("s.txt", b"x")}, headers=H("analyst")).status_code == 200   # retrieved_at optional (reported as an exception)
    assert c.post("/cases/t1/extract", headers=H("analyst")).json()["fields"] == len(load_fields())  # whole catalogue (>= 100 fields)
    fl = c.get("/cases/t1/fields", headers=H("analyst")).json()
    assert all(x["value"] is None for x in fl)                                       # nothing fabricated
    assert c.post("/cases/t1/fields/price_band_upper/correct", json={"value": "700", "reason": ""},
                  headers=H("reviewer")).status_code == 409                          # reason required
    assert c.post("/cases/t1/fields/price_band_upper/correct", json={"value": "700", "reason": "ad p1"},
                  headers=H("analyst")).status_code == 403
    assert c.post("/cases/t1/fields/price_band_upper/correct", json={"value": "700", "reason": "ad p1"},
                  headers=H("reviewer")).status_code == 409                          # unsourced field needs a citation
    assert c.post("/cases/t1/fields/price_band_upper/correct", json={"value": "700", "reason": "ad p1",
                  "doc_id": "rhp-001", "page": 1}, headers=H("reviewer")).status_code == 200
    assert c.put("/cases/t1/scenarios", json=[{"name": "A", "amount": "40000000"}], headers=H("reviewer")).status_code == 200
    p = c.post("/cases/t1/policy/run", headers=H("reviewer")).json()
    assert p["blocked"] and all(t["status"] == "manual_review" for t in p["tests"])  # version lock: no policy uploaded
    assert c.post("/cases/t1/approve", headers=H("approver")).status_code == 409     # critical exceptions open
    g = c.post("/cases/t1/generate", headers=H("reviewer")).json()
    assert {"IPO_Working.xlsx", "IC_Note.docx", "IC_Note.pdf", "Exception_Report.xlsx", "Audit_Log.csv"} <= set(g["files"])
    assert c.get("/cases/t1/outputs/IC_Note.docx", headers=H("analyst")).status_code == 200


def test_page_image_audit_versions(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    c = TestClient(main.app); f = tmp_path / "rhp.pdf"; rhp(f)
    c.post("/cases?case_id=t2", headers=H("analyst"))
    c.post("/cases/t2/documents", data={"doc_type": "rhp", "source_owner": "i"},
           files={"file": ("rhp.pdf", f.read_bytes())}, headers=H("analyst"))
    c.post("/cases/t2/extract", headers=H("analyst"))
    from app.core.models import ExtractedField, ValidationStatus as V
    k = main.CASES["t2"]
    k.session._source["price_band_upper"].doc_id, k.session._source["price_band_upper"].page = "rhp-001", 1
    r = c.get("/cases/t2/fields/price_band_upper/page-image", headers=H("analyst"))
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
    assert c.get("/cases/t2/fields/promoter_pledge/page-image", headers=H("analyst")).status_code == 404
    c.post("/cases/t2/fields/price_band_upper/correct", json={"value": "700", "reason": "r", "doc_id": "rhp-001", "page": 1},
           headers=H("reviewer"))
    assert c.get("/cases/t2/audit", headers=H("reviewer")).json()[0]["action"] == "correct"
    assert c.get("/cases/t2/versions", headers=H("analyst")).json()["current"] == 1
    assert c.get("/cases", headers=H("analyst")).json()[0]["case_id"] == "t2"


def test_conflicts_resolution_and_outputs(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    c = TestClient(main.app); f = tmp_path / "rhp.pdf"; rhp(f)
    c.post("/cases?case_id=t3", headers=H("analyst"))
    c.post("/cases/t3/documents", data={"doc_type": "rhp", "source_owner": "i"},
           files={"file": ("rhp.pdf", f.read_bytes())}, headers=H("analyst"))
    obs = [{"field": "price_band_upper", "value": "700", "source_type": "rhp", "doc_id": "rhp-001", "page": 1},
           {"field": "price_band_upper", "value": "710", "source_type": "market_snapshot", "doc_id": "snap-1"},
           {"field": "price_band_lower", "value": "650", "source_type": "rhp", "doc_id": "rhp-001"},
           {"field": "price_band_lower", "value": "650.00", "source_type": "market_snapshot", "doc_id": "snap-1"}]
    assert c.put("/cases/t3/observations", json=obs, headers=H("analyst")).status_code == 403     # analysts may not set observations
    assert c.put("/cases/t3/observations", json=obs, headers=H("reviewer")).status_code == 409    # needs a review session (audit)
    c.post("/cases/t3/extract", headers=H("analyst"))
    assert c.put("/cases/t3/observations", json=obs, headers=H("reviewer")).json()["conflicts"] == 1
    g = c.get("/cases/t3/conflicts", headers=H("analyst")).json()
    assert g[0]["field"] == "price_band_upper" and g[0]["suggested"] == "rhp-001" and not g[0]["resolved"]
    body = {"chosen_index": 0, "rationale": "RHP governs"}
    assert c.post("/cases/t3/conflicts/price_band_upper/resolve", json=body, headers=H("analyst")).status_code == 403
    assert c.post("/cases/t3/conflicts/price_band_upper/resolve", json={**body, "rationale": " "}, headers=H("reviewer")).status_code == 409
    assert c.post("/cases/t3/conflicts/price_band_upper/resolve", json=body, headers=H("reviewer")).status_code == 200
    g = c.get("/cases/t3/conflicts", headers=H("analyst")).json()[0]
    assert g["resolved"] and g["chosen"]["doc_id"] == "rhp-001" and g["rationale"] == "RHP governs"
    assert any(a["action"] == "resolve_conflict" for a in c.get("/cases/t3/audit", headers=H("reviewer")).json())
    assert c.get("/cases/t3/outputs", headers=H("analyst")).json() == []
    c.post("/cases/t3/generate", headers=H("reviewer"))
    assert "IC_Note.docx" in c.get("/cases/t3/outputs", headers=H("analyst")).json()


def test_no_session_endpoints_do_not_500(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    c = TestClient(main.app, raise_server_exceptions=False)
    c.post("/cases?case_id=n", headers=H("analyst"))
    for path in ["fields", "exceptions", "audit", "versions", "outputs", "conflicts"]:
        assert c.get(f"/cases/n/{path}", headers=H("analyst")).status_code == 200, path
    for method, path in [("post", "fields/x/accept"), ("post", "policy/run"), ("post", "generate"),
                         ("post", "approve"), ("get", "diff?a=1&b=2"), ("get", "fields/x/page-image")]:
        assert getattr(c, method)(f"/cases/n/{path}", headers=H("approver")).status_code == 409, path


def test_citation_required_and_checked(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    c = TestClient(main.app); f = tmp_path / "rhp.pdf"; rhp(f)
    c.post("/cases?case_id=c1", headers=H("analyst"))
    c.post("/cases/c1/documents", data={"doc_type": "rhp", "source_owner": "i"},
           files={"file": ("rhp.pdf", f.read_bytes())}, headers=H("analyst"))
    c.post("/cases/c1/extract", headers=H("analyst"))
    url = "/cases/c1/fields/price_band_upper/correct"
    ok = {"value": "700", "reason": "r"}
    assert c.post(url, json=ok, headers=H("reviewer")).status_code == 409                                # none
    assert c.post(url, json={**ok, "doc_id": "rhp-001"}, headers=H("reviewer")).status_code == 409       # no page
    assert c.post(url, json={**ok, "doc_id": "nope", "page": 1}, headers=H("reviewer")).status_code == 409
    assert c.post(url, json={**ok, "doc_id": "rhp-001", "page": 99}, headers=H("reviewer")).status_code == 409
    # value not on the cited page -> accepted but flagged as unverified citation
    r = c.post(url, json={"value": "999", "reason": "r", "doc_id": "rhp-001", "page": 1}, headers=H("reviewer"))
    assert r.status_code == 200 and "value not found on page" in r.json()["reason"]
    ex = c.get("/cases/c1/exceptions", headers=H("reviewer")).json()
    assert any(x["category"] == "unverified_citation" and x["item"] == "price_band_upper" for x in ex)
    # value present on the page -> verified, shows source in the field and audit log
    c.post(url, json={"value": "700", "reason": "r2", "doc_id": "rhp-001", "page": 1}, headers=H("reviewer"))
    fld = next(x for x in c.get("/cases/c1/fields", headers=H("reviewer")).json() if x["name"] == "price_band_upper")
    assert (fld["doc_id"], fld["page"], fld["confidence"], fld["status"]) == ("rhp-001", 1, 0.9, "corrected")
    assert not any(x["category"] == "unverified_citation" for x in c.get("/cases/c1/exceptions", headers=H("reviewer")).json())
    row = [a for a in c.get("/cases/c1/audit", headers=H("reviewer")).json() if a["action"] == "correct"][-1]
    assert (row["source_file"], row["page_section"]) == ("rhp-001", 1)
    assert c.get("/cases/c1/documents", headers=H("analyst")).json()[0]["doc_id"] == "rhp-001"


def test_unverified_citation_blocks_approval(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    c = TestClient(main.app); f = tmp_path / "rhp.pdf"; rhp(f)
    U = lambda user, role: {"X-User": user, "X-Role": role}
    c.post("/cases?case_id=b1", headers=H("analyst"))
    c.post("/cases/b1/documents", data={"doc_type": "rhp", "source_owner": "i"},
           files={"file": ("rhp.pdf", f.read_bytes())}, headers=H("analyst"))
    c.post("/cases/b1/extract", headers=H("analyst"))
    crit = [x["name"] for x in c.get("/cases/b1/fields", headers=H("analyst")).json() if x["critical"]]
    fix = lambda n, v, user="alice": c.post(f"/cases/b1/fields/{n}/correct", headers=U(user, "reviewer"),
                                            json={"value": v, "reason": "from RHP", "doc_id": "rhp-001", "page": 1})
    for n in crit:
        assert fix(n, "700").status_code == 200                              # 700 is printed on page 1 -> verified
    ex = c.get("/cases/b1/exceptions", headers=H("analyst")).json()
    assert not any(x["severity"] in ("critical", "high") and x["status"] == "open" for x in ex)

    fix("price_band_lower", "999")                                           # not on the cited page
    row = next(x for x in c.get("/cases/b1/exceptions", headers=H("analyst")).json() if x["category"] == "unverified_citation")
    assert (row["severity"], row["status"]) == ("high", "open")
    r = c.post("/cases/b1/approve", headers=U("boss", "approver"))
    assert r.status_code == 409 and "block approval" in r.json()["detail"]

    ack = lambda user, role, why: c.post("/cases/b1/fields/price_band_lower/acknowledge-citation",
                                         json={"rationale": why}, headers=U(user, role))
    assert ack("bob", "analyst", "ok").status_code == 403                    # role
    assert ack("bob", "reviewer", "  ").status_code == 409                   # rationale required
    assert ack("alice", "reviewer", "figure is in a scanned table").status_code == 409   # not the same person
    assert c.post("/cases/b1/approve", headers=U("boss", "approver")).status_code == 409  # still blocked
    assert ack("bob", "reviewer", "figure is in a scanned table image, checked visually").status_code == 200
    row = next(x for x in c.get("/cases/b1/exceptions", headers=H("analyst")).json() if x["category"] == "unverified_citation")
    assert row["status"].startswith("acknowledged by bob")
    audit = c.get("/cases/b1/audit", headers=U("bob", "reviewer")).json()
    assert any(a["action"] == "acknowledge_unverified_citation" and a["reviewer"] == "bob" for a in audit)
    assert c.post("/cases/b1/approve", headers=U("boss", "approver")).status_code == 409  # exceptions clear, but nothing generated yet
    assert c.post("/cases/b1/generate", headers=U("alice", "reviewer")).status_code == 200
    assert c.post("/cases/b1/approve", headers=U("boss", "approver")).status_code == 200  # unblocked

    # re-correcting after approval opens v2 and drops the acknowledgement for the new value
    fix("price_band_lower", "888")
    assert next(x for x in c.get("/cases/b1/exceptions", headers=H("analyst")).json()
                if x["category"] == "unverified_citation")["status"] == "open"
    assert c.post("/cases/b1/approve", headers=U("boss", "approver")).status_code == 409
    # fixing the citation itself (value present on page) removes the item entirely
    fix("price_band_lower", "650")
    assert not any(x["category"] == "unverified_citation" for x in c.get("/cases/b1/exceptions", headers=H("analyst")).json())
    assert ack("bob", "reviewer", "n/a").status_code == 409                  # nothing unverified to acknowledge
    assert c.post("/cases/b1/approve", headers=U("boss", "approver")).status_code == 409   # v2 has no outputs yet: stale
    assert c.post("/cases/b1/generate", headers=U("alice", "reviewer")).status_code == 200
    assert c.post("/cases/b1/approve", headers=U("boss", "approver")).status_code == 200
