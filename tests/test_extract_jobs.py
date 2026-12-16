"""Background extraction: real progress counters, success / failure / cancel states, no change on cancel or failure."""
import time

import fitz
from fastapi.testclient import TestClient

from app.api import main
from app.jobs import Job
from app.pipeline import Case

H = {"X-User": "t", "X-Role": "analyst"}


def rhp(path):
    d = fitz.open()
    for title in ("Basic Terms of the Offer", "Capital Structure"):
        d.new_page().insert_text((72, 72), title + " " + "x" * 80)
    d.set_toc([[1, "Basic Terms of the Offer", 1], [1, "Capital Structure", 2]]); d.save(str(path))


def setup(tmp_path, monkeypatch, cid="j1", upload=True):
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear(); main.JOBS.clear()
    c = TestClient(main.app); c.post(f"/cases?case_id={cid}", headers=H)
    if upload:
        f = tmp_path / "rhp.pdf"; rhp(f)
        c.post(f"/cases/{cid}/documents", data={"doc_type": "rhp", "source_owner": "issuer"}, files={"file": ("rhp.pdf", f.read_bytes())}, headers=H)
    return c


def wait(c, cid, until=("succeeded", "failed", "cancelled"), t=20):
    end = time.time() + t
    while time.time() < end:
        j = c.get(f"/cases/{cid}/extract/status", headers=H).json()
        if j["state"] in until:
            return j
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_idle_then_success_with_real_counters(tmp_path, monkeypatch):
    c = setup(tmp_path, monkeypatch)
    assert c.get("/cases/j1/extract/status", headers=H).json()["state"] == "idle"
    r = c.post("/cases/j1/extract/start", headers=H)
    assert r.status_code == 202 and r.json()["state"] == "running"
    j = wait(c, "j1")
    assert j["state"] == "succeeded" and j["percent"] == 100 and j["fields"] > 100 and j["error"] is None
    assert main.CASES["j1"].session is not None and len(main.CASES["j1"].fields) == j["fields"]
    assert (tmp_path / "cases" / "j1" / "state.json").exists()                     # persisted without a request


def test_progress_reports_stage_and_counts_and_percent_is_monotonic(monkeypatch):
    job = Job(); seen = []
    for stage, d, t in [("pages", 0, 554), ("pages", 277, 554), ("pages", 554, 554), ("tables", 10, 40), ("tables", 40, 40),
                        ("sections", 1, 1), ("fields", 0, 208), ("fields", 104, 208), ("fields", 208, 208), ("other documents", 0, 3), ("other documents", 3, 3)]:
        job.progress(stage, d, t); seen.append(job.percent())
    assert seen == sorted(seen) and seen[0] == 0 and seen[-1] == 99            # never claims 100 until the job has succeeded
    assert job.view()["stage_label"] == "Reading other offer documents" and job.view()["done"] == 3 and job.view()["total"] == 3
    job.state = "succeeded"; assert job.percent() == 100


def test_failure_state_and_message_and_case_untouched(tmp_path, monkeypatch):
    c = setup(tmp_path, monkeypatch)
    def boom(self, llm=None, rhp_doc_id=None, progress=None):
        progress("pages", 1, 2); raise RuntimeError("disk on fire")
    monkeypatch.setattr(Case, "extract", boom)
    assert c.post("/cases/j1/extract/start", headers=H).status_code == 202
    j = wait(c, "j1")
    assert j["state"] == "failed" and "disk on fire" in j["error"] and main.CASES["j1"].session is None


def test_cancel_stops_the_job_and_leaves_previous_result(tmp_path, monkeypatch):
    c = setup(tmp_path, monkeypatch)
    assert c.post("/cases/j1/extract", headers=H).status_code == 200            # a previous, complete extraction
    before = list(main.CASES["j1"].fields)
    def slow(self, llm=None, rhp_doc_id=None, progress=None):
        for k in range(1000):
            progress("fields", k, 1000); time.sleep(0.02)
    monkeypatch.setattr(Case, "extract", slow)
    assert c.post("/cases/j1/extract/start", headers=H).status_code == 202
    wait(c, "j1", until=("running",))
    time.sleep(0.2)
    assert c.post("/cases/j1/extract/cancel", headers=H).json()["state"] == "cancelling"
    j = wait(c, "j1")
    assert j["state"] == "cancelled" and j["percent"] < 100
    assert main.CASES["j1"].fields == before                                     # nothing changed


def test_second_start_is_refused_while_running_and_cancel_when_idle_is_refused(tmp_path, monkeypatch):
    c = setup(tmp_path, monkeypatch)
    assert c.post("/cases/j1/extract/cancel", headers=H).status_code == 409
    def slow(self, llm=None, rhp_doc_id=None, progress=None):
        for k in range(1000):
            progress("fields", k, 1000); time.sleep(0.02)
    monkeypatch.setattr(Case, "extract", slow)
    c.post("/cases/j1/extract/start", headers=H)
    assert c.post("/cases/j1/extract/start", headers=H).status_code == 409
    assert c.post("/cases/j1/extract", headers=H).status_code == 409
    c.post("/cases/j1/extract/cancel", headers=H); wait(c, "j1")


def test_start_without_rhp_is_400_and_unknown_case_404(tmp_path, monkeypatch):
    c = setup(tmp_path, monkeypatch, upload=False)
    assert c.post("/cases/j1/extract/start", headers=H).status_code == 400
    assert c.get("/cases/nope/extract/status", headers=H).status_code == 404


def test_corrupt_pdf_job_fails_cleanly(tmp_path, monkeypatch):
    c = setup(tmp_path, monkeypatch)
    f = main.CASES["j1"].registry.path_of(next(iter(main.CASES["j1"].registry.docs)))
    f.write_bytes(b"not a pdf")
    c.post("/cases/j1/extract/start", headers=H)
    j = wait(c, "j1")
    assert j["state"] == "failed" and j["error"]
