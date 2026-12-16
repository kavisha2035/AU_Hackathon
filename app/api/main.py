"""FastAPI layer. Auth is a stub: X-User and X-Role headers (replace with SSO before real use)."""
from __future__ import annotations
import re, tempfile, threading, time
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from fastapi import Depends, FastAPI, Header, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
from pydantic import BaseModel
import sys as _sys
from app.envfile import load_env
if "pytest" not in _sys.modules:
    load_env()                      # .env next to where the server is started (not during tests)
from app import auth, store
from app.audit.review import ReviewError, UnknownField
from app.core.access import Forbidden
from app.core.models import AuditEvent, Confidentiality, Role
from app.ingest.ocr import OCRError
from app.jobs import ExtractionCancelled, Job
from app.llm_factory import get_extractor, get_narrator, llm_status
from app.pipeline import Case
from app.policy.rating import Rating
from app.policy.runner import Exposure, Scenario, overall_result

CASES: dict[str, Case] = {}
DATA = Path("data/cases")


@asynccontextmanager
async def lifespan(_):
    CASES.update(store.load_all(DATA))          # cases survive a restart
    if auth.mode() == "dev-insecure":
        print("WARNING: IPO_AUTH_MODE=dev-insecure: X-User/X-Role headers are trusted. For local demos and tests only.")
    elif not auth.load_users():
        print("NOTE: no users configured (IPO_USERS_FILE); the API will reject every request until users are added.")
    yield


app = FastAPI(title="IPO Copilot", lifespan=lifespan)


@app.middleware("http")
async def mark_insecure_mode(request, call_next):
    resp = await call_next(request)
    if auth.mode() == "dev-insecure":
        resp.headers["X-Auth-Mode"] = "dev-insecure: role headers are trusted, do not expose this server"
    return resp


@app.middleware("http")
async def persist_after_change(request, call_next):
    """Save the touched case after every successful state-changing request."""
    resp = await call_next(request)
    if request.method != "GET" and resp.status_code < 400:
        m = re.match(r"^/cases/([^/]+)", request.url.path)
        cid = m.group(1) if m else request.query_params.get("case_id")
        if cid in CASES:
            store.save_case(CASES[cid])
    return resp


class User(BaseModel):
    name: str; role: Role


def user(authorization: str | None = Header(None), x_user: str | None = Header(None), x_role: str | None = Header(None)) -> User:
    """Server-side identity. Secure mode (default) takes the role from the logged-in user's record and ignores the
    X-User / X-Role headers; those are trusted only when IPO_AUTH_MODE=dev-insecure (see app/auth.py)."""
    try:
        name, role = auth.authenticate(authorization, x_user, x_role)
    except auth.AuthError as e:
        raise HTTPException(e.status, e.detail, headers={"WWW-Authenticate": "Bearer"} if e.status == 401 else None)
    return User(name=name, role=role)


valid_case_id = store.valid_case_id


class LoginIn(BaseModel):
    username: str; password: str


@app.get("/auth/mode")
def auth_mode():
    return {"mode": auth.mode(), "configured": bool(auth.load_users()) if auth.mode() == "secure" else True}


@app.post("/auth/login")
def login(body: LoginIn):
    try:
        token, name, role = auth.SESSIONS.login(body.username, body.password)
    except auth.AuthError as e:
        raise HTTPException(e.status, e.detail)
    return {"token": token, "username": name, "role": role.value, "expires_in": auth.SESSION_TTL_S}


@app.post("/auth/logout")
def logout(authorization: str | None = Header(None)):
    tok = auth.bearer(authorization)
    if tok:
        auth.SESSIONS.logout(tok)
    return {"ok": True}


@app.get("/auth/me")
def me(u: User = Depends(user)):
    return {"username": u.name, "role": u.role.value}


def case(case_id: str) -> Case:
    if not valid_case_id(case_id) or case_id not in CASES:
        raise HTTPException(404, "case not found")
    return CASES[case_id]


def live(case_id: str) -> Case:
    """Case that has been through extraction (has a review session)."""
    c = case(case_id)
    if c.session is None:
        raise ReviewError("run extraction first")
    return c


@app.exception_handler(Forbidden)
async def _forbidden(_, e):
    from fastapi.responses import JSONResponse
    return JSONResponse({"detail": str(e)}, 403)


@app.exception_handler(UnknownField)
async def _unknown(_, e):
    from fastapi.responses import JSONResponse
    return JSONResponse({"detail": f"unknown field {e.args[0]}"}, 404)


@app.exception_handler(ReviewError)
async def _review(_, e):
    from fastapi.responses import JSONResponse
    return JSONResponse({"detail": str(e)}, 409)


@app.exception_handler(OCRError)
async def _ocr_error(_, e):
    from fastapi.responses import JSONResponse
    return JSONResponse({"detail": f"unreadable scanned page ({type(e).__name__}): {e}", "page": e.page}, 422)


@app.post("/cases")
def create_case(case_id: str, ipo_type: str = "mainboard", approvals_required: int = 1, u: User = Depends(user)):
    if ipo_type not in ("mainboard", "sme"):
        raise HTTPException(400, "ipo_type must be mainboard or sme")
    if not 1 <= approvals_required <= 5:
        raise HTTPException(400, "approvals_required must be 1-5")
    if not valid_case_id(case_id):
        raise HTTPException(400, "case id must be 1-64 characters: letters, digits, '-' or '_', starting with a letter or digit")
    root = (DATA / case_id).resolve()
    if DATA.resolve() not in root.parents:                      # defence in depth: the case folder must sit inside DATA
        raise HTTPException(400, "invalid case id")
    if case_id in CASES or root.exists():
        raise HTTPException(409, f"case {case_id} already exists; existing cases are never overwritten")
    CASES[case_id] = Case(case_id, ipo_type, root, approvals_required=approvals_required)
    return {"case_id": case_id, "ipo_type": ipo_type, "approvals_required": approvals_required}


@app.post("/cases/{case_id}/documents")
async def upload(case_id: str, doc_type: str = Form(...), source_owner: str = Form(...),
                 confidentiality: Confidentiality | None = Form(None), version: str | None = Form(None),
                 retrieved_at: datetime | None = Form(None), file: UploadFile = File(...), u: User = Depends(user)):
    c = case(case_id)
    with tempfile.TemporaryDirectory() as t:
        p = Path(t) / Path(file.filename).name
        data = await file.read()
        if not data:
            raise HTTPException(400, "empty file")
        if Path(file.filename).suffix.lower() == ".pdf" or data[:5] == b"%PDF-":   # a PDF must open and have pages
            import fitz
            try:                                    # from memory: no file handle left locked on failure (Windows)
                with fitz.open(stream=data, filetype="pdf") as d:
                    if d.page_count < 1:
                        raise ValueError("no pages")
            except Exception:                                                     # noqa: BLE001
                raise HTTPException(400, "file is not a readable PDF")
        p.write_bytes(data)
        try:
            d = c.registry.register(p, doc_type, source_owner, confidentiality, version, retrieved_at)
        except ValueError as e:
            raise HTTPException(400, str(e))
    return d


@app.post("/cases/{case_id}/extract")
def extract(case_id: str, u: User = Depends(user)):
    c = case(case_id)
    if _running(case_id):
        raise HTTPException(409, "extraction already running for this case")
    try:
        c.extract(get_extractor())   # None unless IPO_LLM enabled; public docs only (registry gate)
    except StopIteration:
        raise HTTPException(400, "upload an rhp document first")
    except Exception as e:                                           # noqa: BLE001
        if type(e).__name__ in ("FileDataError", "EmptyFileError"):   # unreadable PDF that got past ingestion
            raise HTTPException(400, "the RHP file could not be read as a PDF")
        raise
    return {"fields": len(c.fields), "llm_extraction": llm_status()["enabled"] and c.registry.llm_allowed(c.rhp_id)}


JOBS: dict[str, Job] = {}


def _running(case_id: str) -> bool:
    j = JOBS.get(case_id)
    return bool(j and j.state == "running")


def _extract_job(c: Case, job: Job) -> None:
    try:
        c.extract(get_extractor(), progress=job.progress)
        job.fields = len(c.fields)
        job.llm_extraction = llm_status()["enabled"] and c.registry.llm_allowed(c.rhp_id)
        store.save_case(c)                                          # no request to trigger the persistence middleware
        job.state = "succeeded"
    except ExtractionCancelled:
        job.state = "cancelled"
    except StopIteration:
        job.state, job.error = "failed", "upload an rhp document first"
    except OCRError as e:                                           # scanned page we could not read: say so, never continue
        job.state, job.error = "failed", f"unreadable scanned page ({type(e).__name__}): {e}"
    except Exception as e:                                          # noqa: BLE001
        job.state = "failed"
        job.error = ("the RHP file could not be read as a PDF" if type(e).__name__ in ("FileDataError", "EmptyFileError")
                     else f"extraction failed: {type(e).__name__}: {e}")
    finally:
        job.finished = time.monotonic()


@app.post("/cases/{case_id}/extract/start", status_code=202)
def extract_start(case_id: str, u: User = Depends(user)):
    c = case(case_id)
    if _running(case_id):
        raise HTTPException(409, "extraction already running for this case")
    if not any(d.doc_type == "rhp" for d in c.registry.docs.values()):
        raise HTTPException(400, "upload an rhp document first")
    rhps = [d.doc_id for d in c.registry.docs.values() if d.doc_type == "rhp"]
    if len(rhps) > 1:
        raise ReviewError(f"{len(rhps)} documents of type rhp are registered ({', '.join(rhps)}); a case has one RHP. "
                          f"Register the others as 'prospectus' or another specific type")
    job = JOBS[case_id] = Job()
    threading.Thread(target=_extract_job, args=(c, job), daemon=True, name=f"extract-{case_id}").start()
    return job.view()


@app.get("/cases/{case_id}/extract/status")
def extract_status(case_id: str, u: User = Depends(user)):
    case(case_id)
    j = JOBS.get(case_id)
    return j.view() if j else {"state": "idle", "percent": 0}


@app.post("/cases/{case_id}/extract/cancel")
def extract_cancel(case_id: str, u: User = Depends(user)):
    case(case_id)
    j = JOBS.get(case_id)
    if not j or j.state != "running":
        raise HTTPException(409, "no extraction is running")
    j.cancel.set()
    return {"state": "cancelling"}


@app.get("/cases/{case_id}/fields")
def fields(case_id: str, u: User = Depends(user)):
    c = case(case_id)
    if not c.session:
        return []
    return [{**c.session.view(f.name, u.role).model_dump(mode="json"), "needs_citation": c.session.needs_citation(f.name)}
            for f in c.fields]


class Correction(BaseModel):
    value: str; reason: str
    doc_id: str | None = None; page: int | None = None; excerpt: str | None = None


@app.post("/cases/{case_id}/fields/{name}/accept")
def accept(case_id: str, name: str, u: User = Depends(user)):
    return live(case_id).session.accept(name, u.name, u.role)


def _check_citation(c: Case, value, body: Correction) -> dict:
    """Cited doc must exist and page be in range; flags whether the value actually appears on the page."""
    import fitz
    from app.core.verify import citation_ok
    from app.ingest.parse import parse_pdf
    if not body.doc_id or body.page is None or body.doc_id not in c.registry.docs:
        raise ReviewError("citation must name an uploaded document and a page")
    path = c.registry.path_of(body.doc_id)
    verified = False
    if path.suffix.lower() == ".pdf":
        with fitz.open(str(path)) as d:
            if not 1 <= body.page <= d.page_count:
                raise ReviewError(f"page {body.page} is outside {body.doc_id} (1-{d.page_count})")
        text = parse_pdf(path, pages=[body.page])[0].text
        verified = citation_ok(value, text)
    return dict(doc_id=body.doc_id, page=body.page, excerpt=body.excerpt, verified=verified)


@app.get("/cases/{case_id}/documents")
def list_documents(case_id: str, u: User = Depends(user)):
    from app.core.access import can_view
    return [d for d in case(case_id).registry.docs.values() if can_view(u.role, d.confidentiality)]


@app.post("/cases/{case_id}/fields/{name}/correct")
def correct(case_id: str, name: str, body: Correction, u: User = Depends(user)):
    try:
        v = Decimal(body.value)
    except Exception:
        v = body.value
    c = live(case_id)
    cite = None
    if body.doc_id or body.page:
        cite = _check_citation(c, v, body)
    return c.session.correct(name, v, u.name, u.role, body.reason, cite, require_citation=True)   # every correction needs evidence


class Ack(BaseModel):
    rationale: str


@app.post("/cases/{case_id}/fields/{name}/acknowledge-citation")
def acknowledge_citation(case_id: str, name: str, body: Ack, u: User = Depends(user)):
    return live(case_id).session.acknowledge_citation(name, u.name, u.role, body.rationale)


class CommentBody(BaseModel):
    text: str


@app.post("/cases/{case_id}/fields/{name}/comment")
def comment(case_id: str, name: str, text: str | None = None, body: CommentBody | None = None, u: User = Depends(user)):
    """Comment text from the JSON body {"text": ...} (preferred) or the ?text= query parameter (kept for older clients)."""
    t = (body.text if body else None) or text
    if not t or not t.strip():
        raise HTTPException(400, "comment text is required")
    return live(case_id).session.comment(name, u.name, u.role, t)


class Scen(BaseModel):
    name: str; amount: Decimal | None; multiple: Decimal | None = None


@app.put("/cases/{case_id}/scenarios")
def scenarios(case_id: str, body: list[Scen], u: User = Depends(user)):
    from app.core.access import require
    require(u.role, "enter_scenario")
    case(case_id).scenarios = [Scenario(s.name, s.amount, s.multiple) for s in body]
    return body


@app.post("/cases/{case_id}/policy/run")
def policy(case_id: str, u: User = Depends(user)):
    c = live(case_id); c.run_policy()
    return {"blocked": c.policy_blocked, "overall": overall_result(c.policy_blocked), "policy": c.policy_info, "tests": c.tests_for(u.role)}


@app.get("/cases/{case_id}/metrics")
def metrics(case_id: str, u: User = Depends(user)):
    """Calculated metrics with source status and lineage (every input -> extracted field -> document and page).
    Built from the extracted fields only, so no confidential exposure data is involved."""
    c = case(case_id)
    if not c.session:
        return []
    return [dict(metric=m.metric, result=None if m.result is None else str(m.result), unit=m.unit, formula=m.formula,
                 period=m.period, status=m.status, reason=m.status_reason or m.exception, lineage=m.lineage)
            for m in c.metrics()]


@app.get("/cases/{case_id}/exceptions")
def exceptions(case_id: str, u: User = Depends(user)):
    c = case(case_id)
    return c.exceptions(u.role) if c.session else []


@app.post("/cases/{case_id}/generate")
def generate(case_id: str, u: User = Depends(user)):
    from app.core.access import require
    require(u.role, "accept")
    c = live(case_id); out = c.generate(u.name, get_narrator(), u.role)
    return {"version": c.session.version, "files": list(out), "unchanged": c.generate_unchanged, "completeness_pct": c.completeness,
            "ai_narrative": llm_status()["enabled"]}


@app.post("/cases/{case_id}/approve")
def approve(case_id: str, u: User = Depends(user)):
    c = live(case_id)
    v = c.session.version
    ev = c.session.approve(u.name, u.role, c.exceptions(), outputs_ready=v in c.version_outputs)
    if v in c.session.approvals:             # fully approved: leave a record next to that version's (frozen) files
        import json
        (c.root / f"v{v}" / "Approval_Record.json").write_text(json.dumps(
            dict(version=v, snapshot_sha256=c.session._meta()[v]["sha256"], **c.session.approvals[v]), indent=1), encoding="utf-8")
    return ev


@app.get("/cases/{case_id}/outputs/{name}")
def output(case_id: str, name: str, version: int | None = None, u: User = Depends(user)):
    c = case(case_id)
    files = c.outputs if version is None else c.version_outputs.get(version, {})   # any earlier version stays downloadable
    p = files.get(name)
    if not p:
        raise HTTPException(404, "generate outputs first")
    from app.core.access import can_view
    if c.has_confidential() and not can_view(u.role, Confidentiality.CONFIDENTIAL):
        raise Forbidden(f"role {u.role.value} may not download outputs that contain confidential exposure data")
    st = c.outputs_status()
    return FileResponse(p, headers={"X-Output-Version": str(version or st["outputs_version"]),
                                    "X-Outputs-Stale": str(bool(version is None and st["stale"])).lower()})


@app.get("/cases/{case_id}/diff")
def diff(case_id: str, a: int, b: int, u: User = Depends(user)):
    try:
        return live(case_id).session.diff(a, b)
    except KeyError:
        raise ReviewError("version snapshot not found")


@app.get("/cases")
def list_cases(u: User = Depends(user)):
    return [{"case_id": k, "ipo_type": v.ipo_type, "fields": len(v.fields),
             "version": v.session.version if v.session else None,
             "status": v.session.status if v.session else None} for k, v in CASES.items()]


@app.get("/cases/{case_id}/fields/{name}/page-image")
def page_image(case_id: str, name: str, u: User = Depends(user)):
    """Source page image shown beside the value. Respects confidentiality clearance."""
    from fastapi.responses import Response
    from app.core.access import can_view
    from app.ingest.parse import render_page_png
    c = live(case_id)
    f = c.session.original(name)
    if not f.doc_id or not f.page:
        raise HTTPException(404, "no cited page")
    if not can_view(u.role, c.registry.docs[f.doc_id].confidentiality):
        raise Forbidden("no clearance for this document")
    return Response(render_page_png(c.registry.path_of(f.doc_id), f.page), media_type="image/png")


@app.get("/cases/{case_id}/audit")
def audit(case_id: str, version: int | None = None, u: User = Depends(user)):
    c = case(case_id)
    return c.session.audit_rows(u.role, version) if c.session else []


@app.get("/cases/{case_id}/versions")
def versions(case_id: str, u: User = Depends(user)):
    s = case(case_id).session
    if s is None:
        return {"current": 1, "status": "draft", "snapshots": [], "approvals": {}, "history": [], "outputs": {}, "tampered": [],
                "outputs_status": {"outputs_version": None, "current_version": None, "stale": False}}
    c = case(case_id)
    return {"current": s.version, "status": s.status, "snapshots": sorted(s.snapshots), "approvals": s.approvals,
            "history": s.history(), "outputs": {v: sorted(f) for v, f in c.version_outputs.items()},
            "tampered": s.verify_snapshots(), "outputs_status": c.outputs_status()}


@app.get("/cases/{case_id}/versions/{version}/verify")
def verify_version(case_id: str, version: int, u: User = Depends(user)):
    """Do the exported files of this version still match its manifest and frozen snapshot?"""
    c = case(case_id)
    if c.session is None or version not in c.session.snapshots:
        raise HTTPException(404, "no such version")
    return c.verify_version(version)


class Obs(BaseModel):
    field: str; value: str; source_type: str; doc_id: str
    page: int | None = None; label: str = ""


@app.put("/cases/{case_id}/observations")
def set_observations(case_id: str, body: list[Obs], u: User = Depends(user)):
    """Replace the per-source values. Reviewer/approver only; conflicts are detected (never auto-resolved); recorded
    resolutions survive an update (reopened, with history, if the observations they rest on changed); the change itself
    is written to the audit log."""
    from app.core.access import require
    from app.validate import conflicts as cf
    require(u.role, "set_observations")
    c = case(case_id)
    if c.session is None:
        raise ReviewError("run extraction first so the observation change can be audited")
    obs = []
    for o in body:
        try:
            v = Decimal(o.value.replace(",", ""))
        except Exception:
            v = o.value
        obs.append(cf.Observation(o.field, v, o.source_type, o.doc_id, o.page, label=o.label))
    old_sigs, new_sigs = {cf.obs_sig(x) for x in c.observations}, {cf.obs_sig(x) for x in obs}
    c.conflicts, notes = cf.reconcile(c.conflicts, cf.detect(obs + list(c.doc_observations)))   # document-derived observations stay in play
    c.observations = obs
    c.session.record_event(AuditEvent(
        actor=u.name, action="observations_update", timestamp=datetime.now(timezone.utc), role=u.role.value,
        before=f"{len(old_sigs)} observations", after=f"{len(new_sigs)} observations",
        reason=f"added {len(new_sigs - old_sigs)}, removed {len(old_sigs - new_sigs)}; open conflicts "
               f"{sum(1 for k in c.conflicts if not k.resolved)}, resolved {sum(1 for k in c.conflicts if k.resolved)}"
               + ("; " + "; ".join(notes) if notes else "")))
    return {"conflicts": len(c.conflicts), "notes": notes}


@app.get("/cases/{case_id}/conflicts")
def get_conflicts(case_id: str, u: User = Depends(user)):
    from app.core.access import MASK, can_view
    c = case(case_id)

    def vis(o):                       # a value taken from a document the caller may not see is masked
        d = c.registry.docs.get(o.doc_id)
        return o if d is None or can_view(u.role, d.confidentiality) else o.__class__(o.field, MASK, o.source_type, o.doc_id, None, label=o.label)
    return [{"field": k.field, "observations": [vis(o) for o in k.observations], "suggested": k.suggested.doc_id,
             "resolved": k.resolved, "chosen": vis(k.chosen) if k.chosen else None, "rationale": k.rationale, "reviewer": k.reviewer,
             "history": k.history} for k in c.conflicts]


class Resolution(BaseModel):
    chosen_index: int; rationale: str


@app.post("/cases/{case_id}/conflicts/{field}/resolve")
def resolve_conflict(case_id: str, field: str, body: Resolution, u: User = Depends(user)):
    from app.core.access import require
    from app.validate import conflicts as cf
    require(u.role, "resolve_conflict")
    c = case(case_id)
    if c.session is None:
        raise ReviewError("run extraction first so the resolution can be audited")
    k = next((x for x in c.conflicts if x.field == field), None)
    if k is None:
        raise HTTPException(404, "no such conflict")
    try:
        ev = cf.resolve(k, body.chosen_index, u.name, body.rationale, role=u.role.value)
    except (ValueError, IndexError) as e:
        raise ReviewError(str(e))
    c.session.record_event(ev)
    # The reviewer's choice becomes the field's value, cited to the chosen document and page, through the normal correction
    # path and audit trail. This applies whenever the field's current value differs from the choice: a cross-document
    # disagreement that left the field empty, but also an earlier reviewer correction or extraction the choice overrules.
    # (Otherwise the audit log would say "resolved to 700" while the workbook and note kept 710.)
    fld = next((f for f in c.fields if f.name == field), None)
    if fld is not None:
        o = k.chosen
        cur = c.session.effective(field).value
        try:
            same = cur is not None and Decimal(str(cur)) == Decimal(str(o.value))
        except Exception:                                           # noqa: BLE001  non-numeric field
            same = cur is not None and str(cur) == str(o.value)
        if not same and o.doc_id and o.page:
            c.session.correct(field, o.value, u.name, u.role, f"conflict resolved: {body.rationale.strip()}",
                              citation=_check_citation(c, o.value, Correction(value=str(o.value), reason="", doc_id=o.doc_id, page=o.page,
                                                                              excerpt=f"{o.source_type}: {o.value}")))
    return ev


@app.get("/cases/{case_id}/outputs")
def list_outputs(case_id: str, u: User = Depends(user)):
    return sorted(case(case_id).outputs)


@app.get("/llm/status")
def llm_state(u: User = Depends(user)):
    """Never returns keys; shows whether AI narrative is on and whether a private endpoint is configured."""
    return llm_status()


# ---- inputs that have no document parser yet: entered by a reviewer/approver
class ExposureIn(BaseModel):
    issuer_existing: Decimal | None = None; annual_ipo_existing: Decimal | None = None
    capmkt_existing: Decimal | None = None; industry_group_existing: Decimal | None = None
    issuer_limit: Decimal | None = None; annual_ipo_limit: Decimal | None = None; capmkt_limit: Decimal | None = None


@app.put("/cases/{case_id}/exposure")
def set_exposure(case_id: str, body: ExposureIn, u: User = Depends(user)):
    """Capital-market exposure summary figures (INR). CONFIDENTIAL: never echoed back, never sent to an LLM."""
    from app.core.access import require
    require(u.role, "enter_scenario")
    vals = body.model_dump()
    if any(v is not None and v < 0 for v in vals.values()):
        raise HTTPException(400, "exposure figures cannot be negative")
    c = case(case_id); c.exposure = Exposure(**vals)
    c.session and c.session.record_event(AuditEvent(actor=u.name, role=u.role.value, action="enter_exposure",
        timestamp=datetime.now(timezone.utc), reason=f"{sum(v is not None for v in vals.values())} exposure figures entered"))
    return {"entered": sum(v is not None for v in vals.values())}


class RbiIn(BaseModel):
    status: str; note: str = ""


class BankIn(BaseModel):
    paidup_capital_reserves_cr: Decimal | None = None; net_worth_cr: Decimal | None = None; capital_funds_cr: Decimal | None = None


class GmpIn(BaseModel):
    value: Decimal; source: str; as_of: datetime        # unofficial indicator: always shown with source, time and a non-reliance caveat


class InputsIn(BaseModel):
    tech_led: bool | None = None; rbi_defaulter: RbiIn | None = None; bank: BankIn | None = None
    grey_market_premium: GmpIn | None = None; days_blocked: int | None = None; as_of_date: date | None = None


@app.put("/cases/{case_id}/inputs")
def set_inputs(case_id: str, body: InputsIn, u: User = Depends(user)):
    """Reviewer inputs that no document carries. Only the fields sent are changed; each change is audit-logged."""
    from app.core.access import require
    require(u.role, "enter_scenario")
    c = case(case_id); new = body.model_dump(exclude_unset=True, mode="python")
    if body.rbi_defaulter and body.rbi_defaulter.status not in ("pass", "fail"):
        raise HTTPException(400, "rbi_defaulter.status must be pass or fail")
    if (b := new.get("bank")) and any(v is not None and v < 0 for v in b.values()):
        raise HTTPException(400, "bank figures cannot be negative")
    if new.get("days_blocked") is not None and new["days_blocked"] < 0:
        raise HTTPException(400, "days_blocked cannot be negative")
    if new.get("as_of_date"):
        new["as_of_date"] = new["as_of_date"].isoformat()          # stored as text
    c.inputs.update({k: v for k, v in new.items() if v is not None})
    c.session and c.session.record_event(AuditEvent(actor=u.name, role=u.role.value, action="enter_inputs",
        timestamp=datetime.now(timezone.utc), reason="reviewer inputs: " + ", ".join(sorted(new))))
    return {"entered": sorted(new)}


@app.get("/cases/{case_id}/inputs")
def get_inputs(case_id: str, u: User = Depends(user)):
    from app.core.access import can_view
    from app.core.models import Confidentiality as C
    c = case(case_id)
    ins = dict(c.inputs)
    if not can_view(u.role, C.CONFIDENTIAL):
        ins.pop("bank", None)               # bank net worth / capital funds are internal figures
    return {"inputs": ins, "exposure_read_from_document": bool(c.exposure_stated)}


class RatingIn(BaseModel):
    grade: str; outlook: str; entity: str; agency: str = ""


@app.put("/cases/{case_id}/ratings")
def set_ratings(case_id: str, body: list[RatingIn], u: User = Depends(user)):
    from app.core.access import require
    require(u.role, "enter_scenario")
    if any(r.entity not in ("issuer", "facility") for r in body):
        raise HTTPException(400, "entity must be issuer or facility")
    case(case_id).ratings = [Rating(r.grade.strip(), r.outlook.strip().lower(), r.entity, r.agency) for r in body]
    return {"ratings": len(body)}


class AllocationIn(BaseModel):
    investor: str; category: str; shares: Decimal; amount: Decimal
    shares_30d: Decimal = Decimal(0); shares_90d: Decimal = Decimal(0)


class AnchorIn(BaseModel):
    allocations: list[AllocationIn]; qib_shares: Decimal | None = None


@app.put("/cases/{case_id}/anchor")
def set_anchor(case_id: str, body: AnchorIn, u: User = Depends(user)):
    from app.calc.anchor import CATEGORIES, Allocation
    from app.core.access import require
    require(u.role, "enter_scenario")
    bad = [a.category for a in body.allocations if a.category not in CATEGORIES]
    if bad:
        raise HTTPException(400, f"unknown category {bad[0]}; use one of {list(CATEGORIES)}")
    if any(a.shares < 0 or a.amount < 0 or a.shares_30d + a.shares_90d > a.shares for a in body.allocations):
        raise HTTPException(400, "negative figures, or locked shares exceed allotted shares")
    c = case(case_id)
    c.anchor_allocs = [Allocation(**a.model_dump()) for a in body.allocations]; c.qib_shares = body.qib_shares
    return {"allocations": len(c.anchor_allocs)}
