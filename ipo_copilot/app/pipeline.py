"""Orchestrates steps 1-6 for one case (one IPO)."""
from __future__ import annotations
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from app.audit.review import ReviewError, ReviewSession
from app.calc.anchor import analyse
from app.calc.financials import standard_pack
from app.calc.provenance import DEPS, annotate, input_months, input_trust, input_values, node_lineage
from datetime import datetime, timezone
from app.core.models import AuditEvent, ComplianceTest, ExtractedField, Role
from app.extract.extractor import extract_all, load_fields
from app.extract.multidoc import extract_external
from app.extract.llm import LLMClient
from app.extract.section_index import build_index, build_index_from_text, pages_for, parse_contents, section_names
from app.generate.ic_note import build_note, completeness, write_docx, write_pdf
from app.generate.working import write_working
from app.ingest.parse import parse_pdf, toc
from app.ingest.registry import Registry
from app.policy.runner import Exposure, IPOInputs, Scenario, load_rules, policy_info, run_all
from app.validate.conflicts import Conflict, detect, reconcile
from app.validate.report import build_report, write_xlsx

D = Decimal

# Policy results computed from the (CONFIDENTIAL) capital-market exposure summary.
EXPOSURE_RULES = {"ISSUER_LIMIT", "ANNUAL_IPO_LIMIT", "CAPMKT_EXPOSURE_LIMIT", "INDUSTRY_GROUP_MAX"}



def _metric_record(m) -> dict:
    return dict(metric=m.metric, result=None if m.result is None else str(m.result), status=m.status, formula=m.formula,
                exception=m.exception, period=m.period, lineage=m.lineage)


@dataclass
class Case:
    case_id: str
    ipo_type: str
    root: Path
    registry: Registry = None
    session: ReviewSession | None = None
    fields: list[ExtractedField] = field(default_factory=list)
    scenarios: list[Scenario] = field(default_factory=list)
    exposure: Exposure = field(default_factory=Exposure)
    ratings: list = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)
    observations: list = field(default_factory=list)      # per-source values last submitted (for the audit diff)
    doc_observations: list = field(default_factory=list)  # per-document values found by extraction (cross-document conflicts)
    tests: list[ComplianceTest] = field(default_factory=list)
    policy_blocked: str | None = None
    policy_info: dict = field(default_factory=dict)      # which policy version/checksum the last policy run used
    anchor_allocs: list = field(default_factory=list)
    qib_shares: Decimal | None = None
    outputs: dict[str, Path] = field(default_factory=dict)
    index: list = field(default_factory=list)
    rhp_id: str | None = None
    approvals_required: int = 1
    version_outputs: dict[int, dict[str, Path]] = field(default_factory=dict)   # every version's files, kept
    ocr_notes: list[str] = field(default_factory=list)    # pages that needed OCR and could not be read

    def __post_init__(self):
        self.root = Path(self.root); self.root.mkdir(parents=True, exist_ok=True)
        self.registry = self.registry or Registry(self.root / "registry")

    # ---- step 2
    def extract(self, llm: LLMClient | None = None, rhp_doc_id: str | None = None, progress=None) -> list[ExtractedField]:
        """progress(stage, done, total) is called as work proceeds and may raise to cancel; the case is only
        updated when extraction completes, so a cancelled or failed run leaves any previous result untouched."""
        P = progress or (lambda stage, done, total: None)
        rhp = rhp_doc_id or next(d.doc_id for d in self.registry.docs.values() if d.doc_type == "rhp")
        path = self.registry.path_of(rhp)
        all_specs = load_fields()
        fields = [f for f in all_specs if f.get("rhp_section")]       # read from the RHP's sections; the rest come from other documents
        # text only, all pages. Unreadable scanned pages are marked, not fatal, here: they only matter if an
        # extraction section needs them, and that parse below raises. They are recorded for the reviewer.
        quick = parse_pdf(path, on_page=lambda d, t: P("pages", d, t), on_unreadable="mark")
        ocr_notes = [p.error for p in quick if p.method == "unreadable"]
        texts = {p.page: p.text for p in quick}
        index = (build_index(toc(path), len(quick)) if toc(path) else None) or parse_contents(texts) or \
            build_index_from_text(texts, sorted({n for f in fields for n in section_names(f["rhp_section"])}))
        need = sorted({p for f in fields for p in pages_for(index, f["rhp_section"])})
        parsed = {p.page: p for p in parse_pdf(path, pages=need, with_tables=True, on_page=lambda d, t: P("tables", d, t))}   # tables only where needed
        P("sections", 1, 1)
        rhp_result = extract_all(fields, rhp, parsed, index, llm, self.registry.llm_allowed(rhp),
                                 on_field=lambda d, t: P("fields", d, t))
        # other registered offer documents (Prospectus, price band ad, anchor notice ...): candidates per field, never first-wins
        result, doc_obs = extract_external(all_specs, {f.name: f for f in rhp_result}, self.registry, rhp, progress=P)
        self.index, self.rhp_id, self.fields = index, rhp, result
        self.ocr_notes = ocr_notes
        self.doc_observations = doc_obs
        self.conflicts, _ = reconcile([k for k in self.conflicts if k.field not in {o.field for o in doc_obs}],
                                      detect(self.observations + doc_obs))
        self.session = ReviewSession(self.case_id, self.fields, self.approvals_required)
        return self.fields

    def effective_fields(self) -> list[ExtractedField]:
        return [self.session.effective(f.name) for f in self.fields]

    # ---- step 4
    def _val(self, name):
        f = next((x for x in self.effective_fields() if x.name == name), None)
        return f.value if f and isinstance(f.value, Decimal) else None

    def run_policy(self) -> list[ComplianceTest]:
        inp = IPOInputs(price_lo=self._val("price_band_lower"), price_hi=self._val("price_band_upper"),
                        post_issue_shares=self._val("post_issue_shares"),
                        public_shares=self._val("public_shareholding_post_issue"),
                        pats=[self._val(f"restated_pat_fy{y}") for y in (24, 25, 26)], ratings=self.ratings)
        pol = next((d for d in self.registry.docs.values() if d.doc_type == "policy_extract"), None)
        cfg = load_rules()
        self.tests, self.policy_blocked = run_all(inp, self.scenarios, self.exposure, cfg, pol.checksum if pol else None)
        self.policy_info = policy_info(cfg, pol.checksum if pol else None)
        if self.session is not None:          # no review session until extraction has run
            i = self.policy_info
            self.session.record_event(AuditEvent(
                actor="system", action="policy_run", timestamp=datetime.now(timezone.utc),
                after=f"version={i['policy_version']}; expected={i['expected_checksum']}; uploaded={i['uploaded_checksum']}; "
                      f"verified={i['rules_verified']}/{i['rules_total']}; clauses={i['clauses_resolved']}/{i['rules_total']}",
                reason=self.policy_blocked))
        return self.tests

    def _policy_info_now(self) -> dict:
        """Version-lock facts at output time (does not require policy checks to have been run)."""
        pol = next((d for d in self.registry.docs.values() if d.doc_type == "policy_extract"), None)
        return policy_info(load_rules(), pol.checksum if pol else None)

    def _trust_view(self, mets) -> dict:
        """What the workbook shows next to each input and metric: source status and the reason."""
        tr = self.input_trust()
        nodes = annotate(list(mets), tr)
        return {"inputs": {k: {"status": t.status, "source": t.source, "reason": t.reason, "refs": t.refs,
                               "period_months": t.period_months} for k, t in tr.items()},
                "nodes": nodes, "lineage": {n: node_lineage(n, tr) for n in DEPS},
                "exceptions": {m.metric: m.exception for m in mets if m.exception}}

    def fin_inputs(self) -> dict:
        """Calculation inputs in ONE consistent unit system: INR million for money, MILLIONS for share counts,
        INR for price. (The RHP gives PAT in INR mn and shares as a raw count; dividing one by the other
        directly would be wrong by a factor of 1,000,000.) Each input is read from the extracted field(s) named in
        provenance.INPUT_SOURCES; a missing field leaves the input None => 'input missing'."""
        v = input_values(self.effective_fields())
        if v.get("shares") is not None:
            v["shares"] = v["shares"] / D(1_000_000)
        return v

    def input_trust(self) -> dict:
        return input_trust(self.effective_fields(), set(self.session.accepted) if self.session else set())

    def metrics(self):
        """Metrics with source status: unverified if any input is unverified (directly or through another calculation),
        not calculated if an input is missing. The numbers are those of standard_pack, unchanged; periods of unequal or
        unknown length are withheld rather than compared."""
        tr = self.input_trust()
        ms = standard_pack(self.fin_inputs(), "FY26", input_months(tr))
        annotate(ms, tr)
        return ms

    def has_confidential(self) -> bool:
        from app.core.models import Confidentiality as C
        return any(v is not None for v in vars(self.exposure).values()) or \
            any(d.confidentiality == C.CONFIDENTIAL for d in self.registry.docs.values())

    def tests_for(self, role: Role) -> list[ComplianceTest]:
        """Policy results as the role may see them: numbers derived from confidential exposure data are masked."""
        from app.core.access import MASK, can_view
        from app.core.models import Confidentiality as C
        if can_view(role, C.CONFIDENTIAL):
            return self.tests
        return [t.model_copy(update=dict(actual=MASK if t.actual else t.actual, threshold=MASK, note=MASK if t.note else t.note))
                if t.rule_id in EXPOSURE_RULES else t for t in self.tests]

    def exceptions(self, role: Role | None = None) -> list[dict]:
        tests = self.tests if role is None else self.tests_for(role)
        return build_report(self.effective_fields(), self.conflicts, self.registry, self.metrics(), tests)

    # ---- narrative context: PUBLIC RHP excerpts only
    def context_for(self, section: str, max_pages: int = 12, max_chars: int = 12000) -> str | None:
        """Text of an RHP section for the narrative LLM. None if the section is not indexed or the
        document is not public (internal documents never reach a prompt)."""
        if not self.rhp_id or not self.registry.llm_allowed(self.rhp_id):
            return None
        pages = pages_for(self.index, section, cap=max_pages)
        if not pages:
            return None
        parsed = parse_pdf(self.registry.path_of(self.rhp_id), pages=pages)
        return "\n".join(f"[p{p.page}] {p.text.strip()}" for p in parsed)[:max_chars] or None

    # ---- step 5/6: regenerate outputs from the frozen snapshot
    def generate(self, actor: str, llm=None, role=None) -> dict[str, Path]:
        mets = self.metrics()
        # every call freezes a NEW version (snapshot of fields + calculated metrics); earlier drafts and approved versions are kept
        self.session.regenerate(actor, role, [_metric_record(m) for m in mets])
        flds, exc = self.effective_fields(), self.exceptions()
        anchor = analyse(self.anchor_allocs, self.qib_shares) if self.anchor_allocs else None
        v = self.session.version; out = self.root / f"v{v}"
        if out.exists() and any(out.iterdir()):
            raise ReviewError(f"output folder for v{v} already exists; refusing to overwrite a previous version")
        out.mkdir(exist_ok=True)
        fin = self.fin_inputs()
        e = self.exposure
        limits = {"issuer": (e.issuer_existing, e.issuer_limit), "annual_ipo": (e.annual_ipo_existing, e.annual_ipo_limit),
                  "capmkt": (e.capmkt_existing, e.capmkt_limit)}
        write_working(out / "IPO_Working.xlsx", flds, fin, [(s.name, s.amount) for s in self.scenarios],
                      limits, self.tests, anchor, exc, policy_info=self._policy_info_now(),
                      documents=list(self.registry.docs.values()),
                      trust=self._trust_view(mets))
        secs = build_note(self.ipo_type, flds, mets, self.tests, anchor, llm, context_for=self.context_for,
                         accepted=set(self.session.accepted))
        who = f"ai:{getattr(llm, 'model', type(llm).__name__)}"
        for sec in secs:                      # every AI draft (accepted or rejected) is auditable
            if sec.narrative_note:
                self.session.record_event(AuditEvent(
                    actor=who, action="ai_narrative", timestamp=datetime.now(timezone.utc), field=f"section:{sec.key}",
                    after=sec.narrative, reason=sec.narrative_note))
        write_docx(secs, out / "IC_Note.docx"); write_pdf(secs, out / "IC_Note.pdf")
        write_xlsx(exc, out / "Exception_Report.xlsx")
        self.session.export_audit(out / "Audit_Log.csv", Role.APPROVER)
        self.outputs = {p.name: p for p in out.iterdir()}
        self.version_outputs[v] = dict(self.outputs)
        self.completeness = completeness(secs)
        return self.outputs
