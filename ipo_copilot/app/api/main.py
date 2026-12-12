"""FastAPI layer. Auth is a stub: X-User and X-Role headers (replace with SSO before real use)."""
from __future__ import annotations
import re, tempfile
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from fastapi import Depends, FastAPI, Header, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
from pydantic import BaseModel
from app import store
from app.audit.review import ReviewError, UnknownField
from app.core.access import Forbidden
from app.core.models import AuditEvent, Confidentiality, Role
from app.llm_factory import get_extractor, get_narrator, llm_status
from app.pipeline import Case
from app.policy.rating import Rating
from app.policy.runner import Exposure, Scenario

CASES: dict[str, Case] = {}
DATA = Path("data/cases")


@asynccontextmanager
async def lifespan(_):
    CASES.update(store.load_all(DATA))          # cases survive a restart
    yield


app = FastAPI(title="IPO Copilot", lifespan=lifespan)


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


def user(x_user: str = Header(...), x_role: str = Header(...)) -> User:
    try:
        return User(name=x_user, role=Role(x_role))
    except ValueError:
        raise HTTPException(400, "invalid role")


def case(case_id: str) -> Case:
    if case_id not in CASES:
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


@app.post("/cases")
def create_case(case_id: str, ipo_type: str = "mainboard", approvals_required: int = 1, u: User = Depends(user)):
    if ipo_type not in ("mainboard", "sme"):
        raise HTTPException(400, "ipo_type must be mainboard or sme")
    if not 1 <= approvals_required <= 5:
        raise HTTPException(400, "approvals_required must be 1-5")
    CASES[case_id] = Case(case_id, ipo_type, DATA / case_id, approvals_required=approvals_required)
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
    try:
        c.extract(get_extractor())   # None unless IPO_LLM enabled; public docs only (registry gate)
    except StopIteration:
        raise HTTPException(400, "upload an rhp document first")
    except Exception as e:                                           # noqa: BLE001
        if type(e).__name__ in ("FileDataError", "EmptyFileError"):   # unreadable PDF that got past ingestion
            raise HTTPException(400, "the RHP file could not be read as a PDF")
        raise
    return {"fields": len(c.fields), "llm_extraction": llm_status()["enabled"] and c.registry.llm_allowed(c.rhp_id)}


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
    return c.session.correct(name, v, u.name, u.role, body.reason, cite)


class Ack(BaseModel):
    rationale: str


@app.post("/cases/{case_id}/fields/{name}/acknowledge-citation")
def acknowledge_citation(case_id: str, name: str, body: Ack, u: User = Depends(user)):
    return live(case_id).session.acknowledge_citation(name, u.name, u.role, body.rationale)


@app.post("/cases/{case_id}/fields/{name}/comment")
def comment(case_id: str, name: str, text: str, u: User = Depends(user)):
    return live(case_id).session.comment(name, u.name, u.role, text)


class Scen(BaseModel):
    name: str; amount: Decimal | None


@app.put("/cases/{case_id}/scenarios")
def scenarios(case_id: str, body: list[Scen], u: User = Depends(user)):
    from app.core.access import require
    require(u.role, "enter_scenario")
    case(case_id).scenarios = [Scenario(s.name, s.amount) for s in body]
    return body


@app.post("/cases/{case_id}/policy/run")
def policy(case_id: str, u: User = Depends(user)):
    c = live(case_id); c.run_policy()
    return {"blocked": c.policy_blocked, "tests": c.tests_for(u.role)}


@app.get("/cases/{case_id}/exceptions")
def exceptions(case_id: str, u: User = Depends(user)):
    c = case(case_id)
    return c.exceptions(u.role) if c.session else []


@app.post("/cases/{case_id}/generate")
def generate(case_id: str, u: User = Depends(user)):
    from app.core.access import require
    require(u.role, "accept")
    c = live(case_id); out = c.generate(u.name, get_narrator(), u.role)
    return {"version": c.session.version, "files": list(out), "completeness_pct": c.completeness,
            "ai_narrative": llm_status()["enabled"]}


@app.post("/cases/{case_id}/approve")
def approve(case_id: str, u: User = Depends(user)):
    c = live(case_id)
    return c.session.approve(u.name, u.role, c.exceptions())


@app.get("/cases/{case_id}/outputs/{name}")
def output(case_id: str, name: str, u: User = Depends(user)):
    c = case(case_id)
    p = c.outputs.get(name)
    if not p:
        raise HTTPException(404, "generate outputs first")
    from app.core.access import can_view
    if c.has_confidential() and not can_view(u.role, Confidentiality.CONFIDENTIAL):
        raise Forbidden(f"role {u.role.value} may not download outputs that contain confidential exposure data")
    return FileResponse(p)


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
def audit(case_id: str, u: User = Depends(user)):
    c = case(case_id)
    return c.session.audit_rows(u.role) if c.session else []


@app.get("/cases/{case_id}/versions")
def versions(case_id: str, u: User = Depends(user)):
    s = case(case_id).session
    if s is None:
        return {"current": 1, "status": "draft", "snapshots": [], "approvals": {}}
    return {"current": s.version, "status": s.status, "snapshots": sorted(s.snapshots), "approvals": s.approvals}


class Obs(BaseModel):
    field: str; value: str; source_type: str; doc_id: str
    page: int | None = None; label: str = ""


@app.put("/cases/{case_id}/observations")
def set_observations(case_id: str, body: list[Obs], u: User = Depends(user)):
    """Submit per-source values; conflicts are detected (never auto-resolved)."""
    from app.validate import conflicts as cf
    obs = []
    for o in body:
        try:
            v = Decimal(o.value.replace(",", ""))
        except Exception:
            v = o.value
        obs.append(cf.Observation(o.field, v, o.source_type, o.doc_id, o.page, label=o.label))
    c = case(case_id); c.conflicts = cf.detect(obs)
    return {"conflicts": len(c.conflicts)}


@app.get("/cases/{case_id}/conflicts")
def get_conflicts(case_id: str, u: User = Depends(user)):
    return [{"field": k.field, "observations": k.observations, "suggested": k.suggested.doc_id,
             "resolved": k.resolved, "chosen": k.chosen, "rationale": k.rationale, "reviewer": k.reviewer}
            for k in case(case_id).conflicts]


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
