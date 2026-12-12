"""Regression tests for the audit's security / data-integrity findings:
case-id path traversal, case overwrite, self-asserted roles, and conflict-observation permissions / preservation."""
import json
import time
from pathlib import Path

import fitz
import pytest
import yaml
from fastapi.testclient import TestClient

from app import auth, store
from app.api import main

DEV = lambda role, u="u": {"X-User": u, "X-Role": role}


def pdf(path):
    d = fitz.open()
    for t in ("Basic Terms of the Offer", "Capital Structure"):
        d.new_page().insert_text((72, 72), t + " " + "x" * 80)
    d.set_toc([[1, "Basic Terms of the Offer", 1], [1, "Capital Structure", 2]]); d.save(str(path))


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "data" / "cases"); main.CASES.clear(); auth.SESSIONS.clear()
    (tmp_path / "data" / "cases").mkdir(parents=True)
    return TestClient(main.app), tmp_path


def users_file(tmp_path, monkeypatch, users=None):
    users = users or {"ann": ("analyst", "analyst-password-1"), "rev": ("reviewer", "reviewer-password-1"), "app": ("approver", "approver-password-1")}
    p = tmp_path / "users.yaml"
    p.write_text(yaml.safe_dump({"users": [{"username": u, "role": r, "password_hash": auth.hash_password(pw, 1000)} for u, (r, pw) in users.items()]}), encoding="utf-8")
    monkeypatch.setenv("IPO_USERS_FILE", str(p)); return p


def login(c, user, pw):
    r = c.post("/auth/login", json={"username": user, "password": pw}); assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


# ---------------------------------------------------------------- 1. case-id path traversal
BAD_IDS = ["../evil", "..%2Fevil", "..\\evil", "a/b", "/abs", "C:\\x", ".hidden", "-lead", "_lead", "a b", "", " ", "x" * 65, "evil\x00", "..", ".", "a..b/../../c", "é", "a%2Fb"]


@pytest.mark.parametrize("bad", BAD_IDS)
def test_traversal_and_invalid_case_ids_are_rejected_and_nothing_is_created(api, bad):
    c, tmp = api
    r = c.post("/cases", params={"case_id": bad}, headers=DEV("analyst"))
    assert r.status_code in (400, 422), (bad, r.status_code, r.text)
    assert main.CASES == {}
    assert sorted(p.name for p in tmp.iterdir()) == ["data"]                           # nothing next to the data dir
    assert list((tmp / "data" / "cases").iterdir()) == []                                # nothing inside it either


def test_valid_ids_still_work_and_live_inside_data(api):
    c, tmp = api
    for ok in ("t1", "ui12345x", "A_b-9", "x" * 64):
        assert c.post("/cases", params={"case_id": ok}, headers=DEV("analyst")).status_code == 200
        root = Path(main.CASES[ok].root).resolve()
        assert (tmp / "data" / "cases").resolve() in root.parents


def test_traversal_in_the_url_path_reaches_no_case_and_no_file(api):
    c, _ = api
    c.post("/cases?case_id=ok1", headers=DEV("analyst"))
    for p in ("/cases/..%2Fok1/fields", "/cases/%2E%2E/fields", "/cases/ok1%2F..%2Fok1/fields", "/cases/../fields"):
        assert c.get(p, headers=DEV("analyst")).status_code in (404, 405, 422)


def test_a_tampered_state_file_cannot_load_a_case_outside_its_folder(tmp_path):
    data = tmp_path / "cases"; (data / "good").mkdir(parents=True); (data / "bad").mkdir()
    for folder, cid in (("good", "good"), ("bad", "../escape")):
        (data / folder / "registry").mkdir()
        json.dump({"case_id": cid, "ipo_type": "mainboard"}, open(data / folder / store.STATE_FILE, "w"))
    assert list(store.load_all(data)) == ["good"]
    (data / "swap").mkdir(); (data / "swap" / "registry").mkdir()
    json.dump({"case_id": "good", "ipo_type": "mainboard"}, open(data / "swap" / store.STATE_FILE, "w"))
    assert "swap" not in store.load_all(data)                                          # id must equal its folder name


# ---------------------------------------------------------------- 2. existing case is never overwritten
def test_reposting_an_existing_case_id_is_refused_and_keeps_everything(api):
    c, tmp = api; f = tmp / "rhp.pdf"; pdf(f)
    c.post("/cases?case_id=keep", headers=DEV("analyst"))
    c.post("/cases/keep/documents", data={"doc_type": "rhp", "source_owner": "i"}, files={"file": ("rhp.pdf", f.read_bytes())}, headers=DEV("analyst"))
    assert c.post("/cases/keep/extract", headers=DEV("analyst")).status_code == 200
    before = c.get("/cases/keep/fields", headers=DEV("analyst")).json()
    state_before = (main.DATA / "keep" / store.STATE_FILE).read_bytes()
    for who in ("analyst", "reviewer", "approver"):
        r = c.post("/cases?case_id=keep&ipo_type=sme&approvals_required=3", headers=DEV(who))
        assert r.status_code == 409 and "never overwritten" in r.json()["detail"]
    assert c.get("/cases/keep/fields", headers=DEV("analyst")).json() == before and len(before) > 100
    assert len(c.get("/cases/keep/documents", headers=DEV("analyst")).json()) == 1
    assert main.CASES["keep"].ipo_type == "mainboard" and main.CASES["keep"].approvals_required == 1
    assert (main.DATA / "keep" / store.STATE_FILE).read_bytes() == state_before         # file on disk untouched
    main.CASES.clear(); main.CASES.update(store.load_all(main.DATA))                    # and it survives a restart
    assert len(main.CASES["keep"].fields) == len(before)


def test_case_folder_already_on_disk_is_not_adopted_or_clobbered(api):
    c, tmp = api
    (main.DATA / "ghost").mkdir(); (main.DATA / "ghost" / "precious.txt").write_text("keep me")
    assert c.post("/cases?case_id=ghost", headers=DEV("analyst")).status_code == 409
    assert (main.DATA / "ghost" / "precious.txt").read_text() == "keep me"


# ---------------------------------------------------------------- 3. authentication: fail closed, server-side roles
def test_default_mode_is_secure_and_unknown_modes_fail_closed(monkeypatch):
    monkeypatch.delenv("IPO_AUTH_MODE", raising=False); assert auth.mode() == "secure"
    for junk in ("", "dev", "insecure", "off", "DEV_INSECURE", "true"):
        monkeypatch.setenv("IPO_AUTH_MODE", junk); assert auth.mode() == "secure", junk
    monkeypatch.setenv("IPO_AUTH_MODE", "dev-insecure"); assert auth.mode() == "dev-insecure"


def test_secure_mode_rejects_self_asserted_roles(api, monkeypatch):
    c, tmp = api; monkeypatch.setenv("IPO_AUTH_MODE", "secure"); users_file(tmp, monkeypatch)
    for h in (DEV("approver"), {"X-Role": "approver"}, {}, {"Authorization": "Bearer forged"}, {"Authorization": "Basic YTpi"}, {"Authorization": "Bearer "}):
        assert c.get("/cases", headers=h).status_code == 401
        assert c.post("/cases?case_id=x1", headers=h).status_code == 401
    assert main.CASES == {}


def test_role_comes_from_the_server_record_not_from_headers(api, monkeypatch):
    c, tmp = api; monkeypatch.setenv("IPO_AUTH_MODE", "secure"); users_file(tmp, monkeypatch)
    a = login(c, "ann", "analyst-password-1")
    assert c.get("/auth/me", headers=a).json() == {"username": "ann", "role": "analyst"}
    assert c.get("/auth/me", headers={**a, "X-Role": "approver", "X-User": "someone-else"}).json() == {"username": "ann", "role": "analyst"}
    c.post("/cases?case_id=esc", headers=a)
    assert c.put("/cases/esc/exposure", json={"issuer_existing": "1"}, headers={**a, "X-Role": "approver"}).status_code == 403    # still an analyst
    assert c.post("/cases/esc/approve", headers={**a, "X-Role": "approver"}).status_code in (403, 409)
    r = login(c, "rev", "reviewer-password-1"); ap = login(c, "app", "approver-password-1")
    assert c.get("/auth/me", headers=r).json()["role"] == "reviewer" and c.get("/auth/me", headers=ap).json()["role"] == "approver"
    assert c.put("/cases/esc/exposure", json={"issuer_existing": "1", "issuer_limit": "9"}, headers=ap).status_code == 200


def test_login_failures_are_uniform_throttled_and_do_not_reveal_users(api, monkeypatch):
    c, tmp = api; monkeypatch.setenv("IPO_AUTH_MODE", "secure"); users_file(tmp, monkeypatch)
    bad_pw = c.post("/auth/login", json={"username": "ann", "password": "wrong"}); unknown = c.post("/auth/login", json={"username": "nobody", "password": "x"})
    assert bad_pw.status_code == unknown.status_code == 401 and bad_pw.json() == unknown.json()
    for _ in range(auth.MAX_FAILURES):
        c.post("/auth/login", json={"username": "ann", "password": "wrong"})
    assert c.post("/auth/login", json={"username": "ann", "password": "analyst-password-1"}).status_code == 429        # locked even for the right password
    assert c.post("/auth/login", json={"username": "rev", "password": "reviewer-password-1"}).status_code == 200       # others unaffected


def test_no_users_configured_fails_closed(api, monkeypatch, tmp_path):
    c, _ = api; monkeypatch.setenv("IPO_AUTH_MODE", "secure"); monkeypatch.setenv("IPO_USERS_FILE", str(tmp_path / "missing.yaml"))
    assert c.post("/auth/login", json={"username": "a", "password": "b"}).status_code == 503
    assert c.get("/cases", headers=DEV("approver")).status_code == 401
    assert c.get("/auth/mode").json() == {"mode": "secure", "configured": False}


def test_logout_expiry_role_change_and_removed_user_take_effect(api, monkeypatch):
    c, tmp = api; monkeypatch.setenv("IPO_AUTH_MODE", "secure"); up = users_file(tmp, monkeypatch)
    h = login(c, "rev", "reviewer-password-1")
    assert c.get("/auth/me", headers=h).status_code == 200
    c.post("/auth/logout", headers=h); assert c.get("/auth/me", headers=h).status_code == 401
    h = login(c, "rev", "reviewer-password-1")
    users_file(tmp, monkeypatch, {"rev": ("analyst", "reviewer-password-1")})                                         # demoted on the server
    assert c.get("/auth/me", headers=h).json()["role"] == "analyst"
    users_file(tmp, monkeypatch, {"other": ("analyst", "x" * 12)})                                                     # removed
    assert c.get("/auth/me", headers=h).status_code == 401
    users_file(tmp, monkeypatch); h = login(c, "app", "approver-password-1")
    for key, (u, r, exp) in list(auth.SESSIONS._s.items()): auth.SESSIONS._s[key] = (u, r, time.time() - 1)             # expire every session
    assert c.get("/auth/me", headers=h).status_code == 401


def test_malformed_user_entries_never_grant_access_and_hashes_verify(tmp_path, monkeypatch):
    p = tmp_path / "u.yaml"
    p.write_text(yaml.safe_dump({"users": [{"username": "x", "role": "superadmin", "password_hash": auth.hash_password("pw-pw-pw-pw", 1000)},
                                           {"username": "y", "role": "reviewer"}, {"role": "reviewer", "password_hash": "z"},
                                           {"username": "z", "role": "reviewer", "password_hash": auth.hash_password("good-password", 1000)}]}), encoding="utf-8")
    monkeypatch.setenv("IPO_USERS_FILE", str(p)); assert list(auth.load_users()) == ["z"]
    h = auth.hash_password("good-password", 1000)
    assert auth.verify_password("good-password", h) and not auth.verify_password("bad", h) and not auth.verify_password("good-password", "garbage")
    assert h != auth.hash_password("good-password", 1000)                                                              # salted


def test_dev_insecure_mode_is_explicit_and_marked(api, monkeypatch):
    c, _ = api; monkeypatch.setenv("IPO_AUTH_MODE", "dev-insecure")
    r = c.get("/cases", headers=DEV("approver")); assert r.status_code == 200 and "dev-insecure" in r.headers["x-auth-mode"]
    monkeypatch.setenv("IPO_AUTH_MODE", "secure"); assert "x-auth-mode" not in c.get("/auth/mode").headers


# ---------------------------------------------------------------- 4-6. conflict observations
OBS = [{"field": "price_band_upper", "value": "700", "source_type": "rhp", "doc_id": "rhp-001", "page": 1},
       {"field": "price_band_upper", "value": "710", "source_type": "market_snapshot", "doc_id": "snap-1"},
       {"field": "anchor_shares", "value": "100", "source_type": "anchor_letter", "doc_id": "al-1"},
       {"field": "anchor_shares", "value": "101", "source_type": "rhp", "doc_id": "rhp-001", "page": 2}]


@pytest.fixture
def cs(api):
    c, tmp = api; f = tmp / "rhp.pdf"; pdf(f)
    c.post("/cases?case_id=o1", headers=DEV("analyst"))
    c.post("/cases/o1/documents", data={"doc_type": "rhp", "source_owner": "i"}, files={"file": ("rhp.pdf", f.read_bytes())}, headers=DEV("analyst"))
    c.post("/cases/o1/extract", headers=DEV("analyst"))
    return c


def conflicts(c, role="reviewer"): return {k["field"]: k for k in c.get("/cases/o1/conflicts", headers=DEV(role)).json()}


def test_analyst_cannot_create_modify_or_clear_observations(cs):
    c = cs
    assert c.put("/cases/o1/observations", json=OBS, headers=DEV("analyst")).status_code == 403
    assert conflicts(c) == {}
    assert c.put("/cases/o1/observations", json=OBS, headers=DEV("reviewer")).json()["conflicts"] == 2
    for payload in ([], OBS[:2], [{**OBS[1], "value": "700"}] + OBS[2:]):                      # clear / delete / make them agree
        assert c.put("/cases/o1/observations", json=payload, headers=DEV("analyst")).status_code == 403
        assert set(conflicts(c)) == {"price_band_upper", "anchor_shares"} and not any(k["resolved"] for k in conflicts(c).values())


def test_analyst_cannot_bypass_reviewer_resolution(cs):
    c = cs; c.put("/cases/o1/observations", json=OBS, headers=DEV("reviewer"))
    r = c.post("/cases/o1/conflicts/price_band_upper/resolve", json={"chosen_index": 0, "rationale": "I say so"}, headers=DEV("analyst"))
    assert r.status_code == 403 and not conflicts(c)["price_band_upper"]["resolved"]
    assert c.post("/cases/o1/approve", headers=DEV("approver")).status_code == 409                 # open conflicts still block approval


def test_resolution_survives_an_identical_resubmission(cs):
    c = cs; c.put("/cases/o1/observations", json=OBS, headers=DEV("reviewer"))
    assert c.post("/cases/o1/conflicts/price_band_upper/resolve", json={"chosen_index": 0, "rationale": "RHP governs"}, headers=DEV("reviewer", "rev1")).status_code == 200
    first = conflicts(c)["price_band_upper"]
    r = c.put("/cases/o1/observations", json=OBS, headers=DEV("approver", "boss"))
    assert any("price_band_upper: resolution kept" in n for n in r.json()["notes"])
    k = conflicts(c)["price_band_upper"]
    assert k["resolved"] and k["rationale"] == "RHP governs" and k["reviewer"] == "rev1" and k["chosen"]["doc_id"] == "rhp-001" and k == first
    assert not conflicts(c)["anchor_shares"]["resolved"]


def test_changed_observations_reopen_with_history_never_a_silent_keep(cs):
    c = cs; c.put("/cases/o1/observations", json=OBS, headers=DEV("reviewer"))
    c.post("/cases/o1/conflicts/price_band_upper/resolve", json={"chosen_index": 0, "rationale": "RHP governs"}, headers=DEV("reviewer", "rev1"))
    changed = [{**OBS[0], "value": "705"}] + OBS[1:]
    r = c.put("/cases/o1/observations", json=changed, headers=DEV("reviewer", "rev2"))
    assert any("reopened" in n for n in r.json()["notes"])
    k = conflicts(c)["price_band_upper"]
    assert not k["resolved"] and k["rationale"] is None and k["history"][0]["reviewer"] == "rev1" and k["history"][0]["rationale"] == "RHP governs"
    assert c.post("/cases/o1/approve", headers=DEV("approver")).status_code == 409


def test_resolved_record_is_retained_when_observations_stop_disagreeing_and_unresolved_removal_is_audited(cs):
    c = cs; c.put("/cases/o1/observations", json=OBS, headers=DEV("reviewer"))
    c.post("/cases/o1/conflicts/price_band_upper/resolve", json={"chosen_index": 0, "rationale": "RHP governs"}, headers=DEV("reviewer", "rev1"))
    agree = [{**OBS[1], "value": "700"}] + [OBS[0]]
    r = c.put("/cases/o1/observations", json=agree, headers=DEV("reviewer", "rev2"))
    assert set(conflicts(c)) == {"price_band_upper"} and conflicts(c)["price_band_upper"]["resolved"]               # record kept
    assert any("anchor_shares: unresolved conflict removed" in n for n in r.json()["notes"])
    ev = [e for e in c.get("/cases/o1/audit", headers=DEV("reviewer")).json() if e["action"] == "observations_update"]
    assert len(ev) == 2 and ev[-1]["reviewer"] == "rev2" and ev[-1]["role"] == "reviewer" and "anchor_shares: unresolved conflict removed" in ev[-1]["rationale"]


def test_observation_updates_are_audited_with_actor_and_counts(cs):
    c = cs; c.put("/cases/o1/observations", json=OBS, headers=DEV("reviewer", "rev1"))
    e = [x for x in c.get("/cases/o1/audit", headers=DEV("reviewer")).json() if x["action"] == "observations_update"][0]
    assert e["reviewer"] == "rev1" and e["before"] == "0 observations" and e["after"] == "4 observations" and "added 4, removed 0" in e["rationale"]


def test_observations_persist_across_restart_with_resolution_history(cs):
    c = cs; c.put("/cases/o1/observations", json=OBS, headers=DEV("reviewer"))
    c.post("/cases/o1/conflicts/price_band_upper/resolve", json={"chosen_index": 0, "rationale": "RHP governs"}, headers=DEV("reviewer", "rev1"))
    c.put("/cases/o1/observations", json=[{**OBS[0], "value": "705"}] + OBS[1:], headers=DEV("reviewer"))
    main.CASES.clear(); main.CASES.update(store.load_all(main.DATA))
    k = conflicts(c)["price_band_upper"]
    assert not k["resolved"] and k["history"] and len(main.CASES["o1"].observations) == 4


def test_conflict_values_from_confidential_documents_are_masked_for_uncleared_roles(cs, tmp_path):
    c = cs; f = tmp_path / "pol.pdf"; d = fitz.open(); d.new_page().insert_text((72, 72), "synthetic policy"); d.save(str(f))
    doc = c.post("/cases/o1/documents", data={"doc_type": "policy_extract", "source_owner": "bank"}, files={"file": ("pol.pdf", f.read_bytes())}, headers=DEV("approver")).json()
    obs = [{"field": "x", "value": "50", "source_type": "policy_extract", "doc_id": doc["doc_id"]}, {"field": "x", "value": "60", "source_type": "rhp", "doc_id": "rhp-001"}]
    c.put("/cases/o1/observations", json=obs, headers=DEV("reviewer"))
    seen = {o["doc_id"]: o["value"] for o in conflicts(c, "analyst")["x"]["observations"]}
    assert seen[doc["doc_id"]] == "***MASKED***" and str(seen["rhp-001"]) == "60"
    assert str({o["doc_id"]: o["value"] for o in conflicts(c, "approver")["x"]["observations"]}[doc["doc_id"]]) == "50"
