"""Orchestrates steps 1-6 for one case (one IPO)."""
from __future__ import annotations
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from app.audit.review import ReviewSession
from app.calc.anchor import analyse
from app.calc.financials import standard_pack
from datetime import datetime, timezone
from app.core.models import AuditEvent, ComplianceTest, ExtractedField, Role
from app.extract.extractor import extract_all, load_fields
from app.extract.llm import LLMClient
from app.extract.section_index import build_index, build_index_from_text, pages_for
from app.generate.ic_note import build_note, completeness, write_docx, write_pdf
from app.generate.working import write_working
from app.ingest.parse import parse_pdf, toc
from app.ingest.registry import Registry
from app.policy.runner import Exposure, IPOInputs, Scenario, load_rules, run_all
from app.validate.conflicts import Conflict
from app.validate.report import build_report, write_xlsx

D = Decimal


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
    tests: list[ComplianceTest] = field(default_factory=list)
    policy_blocked: str | None = None
    anchor_allocs: list = field(default_factory=list)
    qib_shares: Decimal | None = None
    outputs: dict[str, Path] = field(default_factory=dict)
    index: list = field(default_factory=list)
    rhp_id: str | None = None

    def __post_init__(self):
        self.root = Path(self.root); self.root.mkdir(parents=True, exist_ok=True)
        self.registry = self.registry or Registry(self.root / "registry")

    # ---- step 2
    def extract(self, llm: LLMClient | None = None, rhp_doc_id: str | None = None) -> list[ExtractedField]:
        rhp = rhp_doc_id or next(d.doc_id for d in self.registry.docs.values() if d.doc_type == "rhp")
        path = self.registry.path_of(rhp)
        fields = load_fields()
        quick = parse_pdf(path)                                    # text only, all pages
        index = build_index(toc(path), len(quick)) if toc(path) else \
            build_index_from_text({p.page: p.text for p in quick}, sorted({f["rhp_section"] for f in fields}))
        need = sorted({p for f in fields for p in pages_for(index, f["rhp_section"])})
        parsed = {p.page: p for p in parse_pdf(path, pages=need, with_tables=True)}   # tables only where needed
        self.index, self.rhp_id = index, rhp
        self.fields = extract_all(fields, rhp, parsed, index, llm, self.registry.llm_allowed(rhp))
        self.session = ReviewSession(self.case_id, self.fields)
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
        self.tests, self.policy_blocked = run_all(inp, self.scenarios, self.exposure, load_rules(),
                                                  pol.checksum if pol else None)
        return self.tests

    def metrics(self):
        v = {"pat": self._val("restated_pat_fy26"), "shares": self._val("post_issue_shares"),
             "price": self._val("price_band_upper")}
        return standard_pack(v, "FY26")

    def exceptions(self) -> list[dict]:
        return build_report(self.effective_fields(), self.conflicts, self.registry, self.metrics(), self.tests)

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
    def generate(self, actor: str, llm=None) -> dict[str, Path]:
        self.session.regenerate(actor)
        flds, mets, exc = self.effective_fields(), self.metrics(), self.exceptions()
        anchor = analyse(self.anchor_allocs, self.qib_shares) if self.anchor_allocs else None
        v = self.session.version; out = self.root / f"v{v}"; out.mkdir(exist_ok=True)
        fin = {"pat": self._val("restated_pat_fy26"), "shares": self._val("post_issue_shares"),
               "price": self._val("price_band_upper")}
        e = self.exposure
        limits = {"issuer": (e.issuer_existing, e.issuer_limit), "annual_ipo": (e.annual_ipo_existing, e.annual_ipo_limit),
                  "capmkt": (e.capmkt_existing, e.capmkt_limit)}
        write_working(out / "IPO_Working.xlsx", flds, fin, [(s.name, s.amount) for s in self.scenarios],
                      limits, self.tests, anchor, exc)
        secs = build_note(self.ipo_type, flds, mets, self.tests, anchor, llm, context_for=self.context_for)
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
        self.completeness = completeness(secs)
        return self.outputs
