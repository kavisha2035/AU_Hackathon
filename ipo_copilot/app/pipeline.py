"""Orchestrates steps 1-6 for one case (one IPO)."""
from __future__ import annotations
from dataclasses import dataclass, field, replace
from decimal import Decimal
from pathlib import Path
from app.audit.review import ReviewError, ReviewSession
from app.calc.anchor import analyse
from app.calc.financials import standard_pack
from app.calc.provenance import DEPS, annotate, input_months, input_trust, input_values, node_lineage
from datetime import datetime, timezone
from app.core.models import AuditEvent, ComplianceTest, ExtractedField, Role, ValidationStatus as V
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
    doc_notes: list[str] = field(default_factory=list)    # registered documents a structured reader could not use (shown as exceptions)
    inputs: dict = field(default_factory=dict)            # reviewer inputs: tech_led, rbi_defaulter, bank (cr), grey_market_premium, days_blocked, as_of_date
    anchor_first_page: int | None = None                  # page of the first anchor allocation row (citation for derived anchor fields)
    anchor_source: str | None = None                      # doc_id the anchor allocation list was read from (None = entered by a person)
    anchor_checks: list[str] = field(default_factory=list)  # the anchor letter's own reconciliation (empty = rows add up to its totals)
    generated_context: dict = field(default_factory=dict)  # str(version) -> digest of everything outputs depend on beyond the field snapshot
    generate_unchanged: bool = False                       # last generate() returned the existing outputs (nothing had changed)
    rhp_extras: dict = field(default_factory=dict)        # RHP heading lines / BRLMs / objects / peer table (app.extract.rhp_tables)
    exposure_stated: dict = field(default_factory=dict)   # percentages/amount stated on the exposure slide (CONFIDENTIAL; not masked by field)

    def __post_init__(self):
        self.root = Path(self.root); self.root.mkdir(parents=True, exist_ok=True)
        self.registry = self.registry or Registry(self.root / "registry")

    # ---- step 2
    def extract(self, llm: LLMClient | None = None, rhp_doc_id: str | None = None, progress=None) -> list[ExtractedField]:
        """progress(stage, done, total) is called as work proceeds and may raise to cancel; the case is only
        updated when extraction completes, so a cancelled or failed run leaves any previous result untouched."""
        P = progress or (lambda stage, done, total: None)
        rhps = [d.doc_id for d in self.registry.docs.values() if d.doc_type == "rhp"]
        if rhp_doc_id is None and len(rhps) > 1:        # never silently take the first: the reviewer says which one
            raise ReviewError(f"{len(rhps)} documents of type rhp are registered ({', '.join(rhps)}); a case has one RHP. "
                              f"Register the others as 'prospectus' (or another specific type), or pass rhp_doc_id")
        rhp = rhp_doc_id or rhps[0] if rhps else next(iter(()))        # StopIteration => "upload an rhp document first"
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
        self._read_structured_documents(P)
        self._derive_fields()
        self.session = ReviewSession(self.case_id, self.fields, self.approvals_required)
        return self.fields

    def _derive_fields(self) -> None:
        """Fields the documents imply but do not print, computed in code from cited inputs (never overwrites an extracted value, never
        runs on a missing input). Each carries its inputs and their pages in the excerpt, so the Fields view shows them as DERIVED (CALC)."""
        F = {f.name: f for f in self.fields}
        good = (V.VERIFIED, V.CORRECTED)
        have = lambda *n: all(F.get(k) is not None and isinstance(F[k].value, Decimal) and F[k].status in good for k in n)
        ref = lambda k: f"{k} = {F[k].value:,.0f} ({F[k].doc_id} p{F[k].page})"

        def put(name, value, first, rule, parts, unit=None):
            f = F.get(name)
            if f is None or f.value is not None or f.status == V.NOT_APPLICABLE:
                return
            f.value, f.status, f.confidence, f.doc_id, f.page = value, V.VERIFIED, 0.97, F[first].doc_id, F[first].page
            f.unit = unit or f.unit
            f.excerpt = f"DERIVED (CALC) {rule}: " + "; ".join(parts)
        if have("qib_portion_excl_anchor_shares", "anchor_shares"):
            put("qib_portion_shares", F["qib_portion_excl_anchor_shares"].value + F["anchor_shares"].value, "anchor_shares",
                "QIB excluding anchor + anchor shares", [ref("qib_portion_excl_anchor_shares"), ref("anchor_shares")])
        if have("offer_for_sale_shares", "employee_reservation_shares"):
            net = F["offer_for_sale_shares"].value - F["employee_reservation_shares"].value
            parts = [ref("offer_for_sale_shares"), ref("employee_reservation_shares")]
            if have("qib_portion_shares", "nii_portion_shares", "retail_portion_shares"):
                cat = F["qib_portion_shares"].value + F["nii_portion_shares"].value + F["retail_portion_shares"].value
                parts.append(f"check: QIB + NII + retail = {cat:,.0f} ({'equal' if cat == net else 'differs by ' + format(cat - net, ',.0f')})")
                if abs(cat - net) > 1:
                    self.doc_notes.append(f"net_offer_shares derived as {net:,.0f} but QIB + NII + retail = {cat:,.0f}")
            put("net_offer_shares", net, "offer_for_sale_shares", "offer for sale - employee reservation", parts)
        if self.anchor_allocs and self.anchor_source and F.get("anchor_investors") is not None and F["anchor_investors"].value is None:
            f = F["anchor_investors"]
            f.value, f.status, f.confidence, f.doc_id, f.page = Decimal(len(self.anchor_allocs)), V.VERIFIED, 0.97, self.anchor_source, self.anchor_first_page
            f.excerpt = f"DERIVED (CALC) count of investor rows in the anchor allocation table ({self.anchor_source}); rows total {sum(a.shares for a in self.anchor_allocs):,.0f} shares"
        # AIF / NBFC: only investors whose own name states the category; the letter has no category column, so none is guessed
        import re
        for name, rx in (("anchor_alloc_aif_shares", r"\bAIF\b|alternative investment fund"), ("anchor_alloc_nbfc_shares", r"\bNBFC\b|non[- ]banking financial")):
            f = F.get(name)
            if f is None or f.value is not None or not self.anchor_allocs:
                continue
            hit = [a for a in self.anchor_allocs if re.search(rx, a.investor, re.I)]
            if hit:
                f.value, f.status, f.confidence, f.doc_id, f.page = Decimal(sum(a.shares for a in hit)), V.VERIFIED, 0.97, self.anchor_source, self.anchor_first_page
                f.excerpt = f"DERIVED (CALC) sum of {len(hit)} anchor rows whose name states the category ({self.anchor_source})"
            else:
                f.excerpt = f"no anchor investor in {self.anchor_source} is stated as this category; the letter has no category column, so nothing is assumed"

    def _read_structured_documents(self, P=None) -> None:
        """Documents that are tables, not prose: the anchor letter (per-investor allocation), the rating rationale and the exposure
        slide. A person's entries (API) are never overwritten; a document that cannot be read is reported, not skipped silently."""
        from decimal import Decimal as D
        from app.calc.anchor import Allocation
        from app.extract.anchor_letter import parse_letter, to_allocations
        from app.extract.exposure_doc import parse_exposure_slide
        from app.extract.multidoc import read_pages
        from app.extract.rating_doc import parse_rating
        from app.policy.rating import Rating
        self.doc_notes = []
        for d in self.registry.docs.values():
            try:
                path = self.registry.path_of(d.doc_id)
                if d.doc_type == "rhp" and path.suffix.lower() == ".pdf":
                    from app.extract.rhp_tables import read_rhp_extras
                    self.rhp_extras = read_rhp_extras(path)
                    if not self.rhp_extras.get("peers"):
                        self.doc_notes.append(f"{d.doc_id}: peer comparison table not found or not readable")
                if d.doc_type == "anchor_letter":
                    L = parse_letter(read_pages(path))
                    self.anchor_checks = L.problems
                    if not L.rows or L.problems:
                        self.doc_notes.append(f"{d.doc_id}: anchor allocation table not accepted ({'; '.join(L.problems) or 'no investor rows found'})")
                    elif self.anchor_source in (None, d.doc_id):
                        self.anchor_allocs = [Allocation(a["investor"], a["category"], a["shares"], a["amount"]) for a in to_allocations(L)]
                        self.anchor_source = d.doc_id
                        self.anchor_first_page = L.rows[0].page if L.rows else None
                elif d.doc_type == "rating_rationale":
                    found = parse_rating(read_pages(path))
                    if not found:
                        self.doc_notes.append(f"{d.doc_id}: no credit rating statement recognised")
                    self.ratings = [r for r in self.ratings if getattr(r, "source", "") != d.doc_id] + \
                        [Rating(f["grade"], f["outlook"], f["entity"], f["agency"], source=f"{d.doc_id} p{f['page']}") for f in found]
                elif d.doc_type == "exposure_summary" and path.suffix.lower() == ".pptx":
                    ex = parse_exposure_slide(path)
                    if ex["exposure_inr_cr"] is None and not ex["rows"]:
                        self.doc_notes.append(f"{d.doc_id}: no exposure figures recognised on the slide")
                    else:
                        self.exposure_stated = dict(ex, doc_id=d.doc_id)
                        if self.exposure.capmkt_existing is None and ex["exposure_inr_cr"] is not None:
                            self.exposure.capmkt_existing = ex["exposure_inr_cr"] * D(10) ** 7
            except Exception as e:                                     # noqa: BLE001 - reported to the reviewer, never swallowed
                self.doc_notes.append(f"{d.doc_id} ({d.doc_type}): could not be read: {type(e).__name__}: {e}")

    def as_of(self) -> datetime:
        """Date the case is assessed on, for stale-data checks (reviewer input; default 17 Oct 2026, end of day)."""
        d = self.inputs.get("as_of_date") or "2026-10-17"
        d = d if hasattr(d, "year") else datetime.fromisoformat(str(d)).date()
        return datetime(d.year, d.month, d.day, 23, 59, tzinfo=timezone.utc)

    def effective_exposure(self) -> Exposure:
        """The entered/read exposure; a missing capital-market limit is derived only from the internal % stated on the exposure slide
        and a bank net worth a reviewer entered (nothing is assumed)."""
        e = replace(self.exposure)
        pct = next((r.get("internal_limit_pct") for r in self.exposure_stated.get("rows", []) if r.get("internal_limit_pct") is not None), None)
        nw = (self.inputs.get("bank") or {}).get("net_worth_cr")
        if e.capmkt_limit is None and pct is not None and nw is not None:
            e.capmkt_limit = Decimal(str(nw)) * Decimal(pct) / 100 * Decimal(10) ** 7
            e.capmkt_limit_note = f"Limit = {pct}% x bank net worth {nw} cr entered under Bank parameters."
        elif e.capmkt_limit is None and pct is not None:
            util = next((r.get("utilisation_pct") for r in self.exposure_stated.get("rows", []) if r.get("utilisation_pct")), None)
            amt = self.exposure_stated.get("exposure_inr_cr")
            if util and amt is not None:
                lim = Decimal(amt) / Decimal(util) * Decimal(pct)          # crore: exposure / utilisation% x internal limit%
                e.capmkt_limit = lim * Decimal(10) ** 7
                e.capmkt_limit_note = (f"Limit {lim:,.2f}cr DERIVED from slide utilisation ({amt} cr / {util}% x {pct}%), "
                                       "net worth not stated; not a stated limit.")
        return e

    def effective_fields(self) -> list[ExtractedField]:
        return [self.session.effective(f.name) for f in self.fields]

    # ---- step 4
    def _val(self, name):
        f = next((x for x in self.effective_fields() if x.name == name), None)
        return f.value if f and isinstance(f.value, Decimal) else None

    def run_policy(self) -> list[ComplianceTest]:
        inp = IPOInputs(price_lo=self._val("price_band_lower"), price_hi=self._val("price_band_upper"),
                        post_issue_shares=self._val("post_issue_shares"),
                        public_shares=self._val("public_shareholding_post_issue"), lot=self._val("bid_lot_size"),
                        ofs_shares=self._val("offer_for_sale_shares"), tech_led=bool(self.inputs.get("tech_led")),
                        rbi=self.inputs.get("rbi_defaulter"),
                        pats=[self._val(f"restated_pat_fy{y}") for y in (24, 25, 26)], ratings=self.ratings)
        pol = next((d for d in self.registry.docs.values() if d.doc_type == "policy_extract"), None)
        cfg = load_rules()
        self.tests, self.policy_blocked = run_all(inp, self.scenarios, self.effective_exposure(), cfg, pol.checksum if pol else None)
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
        return any(v not in (None, "") for v in vars(self.exposure).values()) or \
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
        mets = self.metrics()
        rows = build_report(self.effective_fields(), self.conflicts, self.registry, mets, tests, now=self.as_of())
        for m in mets:          # a number computed from an unverified input is reported, not just flagged in the note
            if m.status == "unverified":
                rows.append(dict(category="unverified_calculation", item=m.metric, severity="medium",
                                 detail=m.status_reason or "an input is unverified", status="open"))
        for n in self.doc_notes:
            rows.append(dict(category="unparsed_document", item=n.split(":")[0], severity="medium", status="open", detail=n))
        if not self.anchor_allocs:
            rows.append(dict(category="missing_input", item="anchor_allocations", severity="medium", status="open",
                             detail="no per-investor anchor allocation list was supplied; anchor concentration and lock-in analysis not calculated"))
        if not any(v is not None for v in vars(self.exposure).values()):
            rows.append(dict(category="missing_input", item="capital_market_exposure", severity="medium", status="open",
                             detail="no exposure summary was entered; exposure and limit checks cannot be concluded (no figures are assumed)"))
        if self.session is not None and self.outputs_status()["stale"] and self.version_outputs:
            rows.append(dict(category="stale_outputs", item="generated_outputs", severity="medium", status="open",
                             detail="the case changed after the latest outputs were generated; regenerate before relying on or approving them"))
        return rows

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
        """Freeze a new version and build EVERY output from that one snapshot, so the workbook, note, PDF, exception
        report, audit log and manifest all carry the same values and the same version number."""
        if not self.tests and self.session is not None:
            self.run_policy()          # deterministic checks; blocked/manual-review results are shown, never skipped silently
        mets = self.metrics()
        recs = [_metric_record(m) for m in mets]
        ctx = self._context_digest(llm)
        cur = self.session.version
        self.generate_unchanged = False
        if cur in self.session.snapshots and cur in self.version_outputs and self.generated_context.get(str(cur)) == ctx \
                and self.session._meta().get(cur, {}).get("sha256") == self.session._digest(self.session._current_snap(), recs):
            self.generate_unchanged = True        # same snapshot, same inputs: no new version, no new files
            self.outputs = dict(self.version_outputs[cur])
            return self.outputs
        # every call freezes a NEW version (snapshot of fields + calculated metrics); earlier drafts and approved versions are kept
        self.session.regenerate(actor, role, recs)
        v = self.session.version
        snap = self.session.snapshots[v]
        flds = self.effective_fields()
        if {f.name: f.model_dump(mode="json") for f in flds} != snap:     # outputs must be built from exactly what was frozen
            raise ReviewError(f"v{v}: the values changed while the snapshot was being frozen; regenerate")
        exc = self.exceptions()
        qib = self.qib_shares if self.qib_shares is not None else next(
            (f.value for f in flds if f.name == "qib_portion_shares" and isinstance(f.value, Decimal)), None)
        if qib is None:      # the exchange table gives the QIB portion EXCLUDING the anchor portion: total QIB = that + the anchor shares
            fv = {f.name: f.value for f in flds if isinstance(f.value, Decimal)}
            if fv.get("qib_portion_excl_anchor_shares") is not None and fv.get("anchor_shares") is not None:
                qib = fv["qib_portion_excl_anchor_shares"] + fv["anchor_shares"]
        anchor = analyse(self.anchor_allocs, qib) if self.anchor_allocs else None
        if anchor:
            lk = {f.name: f.value for f in flds if isinstance(f.value, Decimal)}
            if anchor.get("lockin_90d_pct") is None and lk.get("anchor_lockin_90d_pct") is not None and lk.get("anchor_lockin_30d_pct") is not None:
                anchor["lockin_90d_pct"], anchor["lockin_30d_pct"] = lk["anchor_lockin_90d_pct"], lk["anchor_lockin_30d_pct"]   # both RHP clauses
                anchor["exceptions"] = [e for e in anchor["exceptions"] if "lock-in" not in e]
            anchor["source"] = self.anchor_source and f"{self.anchor_source} (anchor letter; rows reconcile to the letter's totals)"
            anchor["investors"] = [dict(investor=a.investor, category=a.category, shares=a.shares, amount=a.amount) for a in self.anchor_allocs]
        out = self.root / f"v{v}"
        if out.exists() and any(out.iterdir()):
            raise ReviewError(f"output folder for v{v} already exists; refusing to overwrite a previous version")
        out.mkdir(exist_ok=True)
        sha = self.session._meta()[v]["sha256"]
        vinfo = {"version": f"v{v}", "snapshot sha256": sha, "status when generated": self.session.status}
        fin = self.fin_inputs()
        e = self.effective_exposure()
        limits = {"issuer": (e.issuer_existing, e.issuer_limit), "annual_ipo": (e.annual_ipo_existing, e.annual_ipo_limit),
                  "capmkt": (e.capmkt_existing, e.capmkt_limit)}
        write_working(out / "IPO_Working.xlsx", flds, fin, [(s.name, s.amount) for s in self.scenarios],
                      limits, self.tests, anchor, exc, policy_info=self._policy_info_now(),
                      documents=list(self.registry.docs.values()),
                      trust=self._trust_view(mets), version_info=vinfo, extras=self.rhp_extras)
        secs = build_note(self.ipo_type, flds, mets, self.tests, anchor, llm, context_for=self.context_for,
                         accepted=set(self.session.accepted), extras=self.rhp_extras, exposure=self.exposure_stated,
                         proposal=self._proposal_rows())
        who = f"ai:{getattr(llm, 'model', type(llm).__name__)}"
        for sec in secs:                      # every AI draft (accepted or rejected) is auditable
            if sec.narrative_note:
                self.session.record_event(AuditEvent(
                    actor=who, action="ai_narrative", timestamp=datetime.now(timezone.utc), field=f"section:{sec.key}",
                    after=sec.narrative, reason=sec.narrative_note))
        title = f"IC Note (DRAFT) - {self.case_id} - v{v} - snapshot {sha[:12]}"
        write_docx(secs, out / "IC_Note.docx", title); write_pdf(secs, out / "IC_Note.pdf", title)
        write_xlsx(exc, out / "Exception_Report.xlsx")
        self.session.export_audit(out / "Audit_Log.csv", Role.APPROVER)
        self._write_manifest(out, v, sha, flds, mets)
        self.outputs = {p.name: p for p in out.iterdir()}
        self.version_outputs[v] = dict(self.outputs)
        self.generated_context[str(v)] = ctx
        self.completeness = completeness(secs)
        return self.outputs

    def _proposal_rows(self) -> list[dict]:
        from app.policy.runner import shares_for
        price, lot, post = self._val("price_band_upper"), self._val("bid_lot_size"), self._val("post_issue_shares")
        rows = []
        for s in self.scenarios:
            mx, al = shares_for(s, price, lot)
            rows.append(dict(name=s.name, bid=s.amount, multiple=s.multiple, price=price, lot=lot, max_shares=mx, allot_shares=al, post_issue_shares=post))
        return rows

    def _context_digest(self, llm=None) -> str:
        """Inputs that shape the outputs but are not in the field snapshot (policy results, inputs, anchor rows, RHP lists)."""
        import hashlib, json
        part = [[(t.rule_id, t.scenario, t.status.value, t.actual, t.threshold, t.note) for t in self.tests], self.inputs,
                [vars(a) for a in self.anchor_allocs], self.rhp_extras, self.exposure_stated, [vars(r) for r in self.ratings],
                [vars(x) for x in self.scenarios], vars(self.effective_exposure()), getattr(llm, "model", type(llm).__name__) if llm else None]
        return hashlib.sha256(json.dumps(part, sort_keys=True, default=str).encode()).hexdigest()

    def _write_manifest(self, out: Path, v: int, sha: str, flds, mets) -> None:
        import hashlib, json
        files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.iterdir())}
        manifest = dict(
            case_id=self.case_id, version=v, status_when_generated=self.session.status, snapshot_sha256=sha,
            generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            fields={f.name: dict(value=None if f.value is None else str(f.value), status=f.status.value, doc_id=f.doc_id, page=f.page)
                    for f in flds},
            metrics={m.metric: dict(result=None if m.result is None else str(m.result), status=m.status) for m in mets},
            files=files)
        (out / "Version_Manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")

    def verify_version(self, v: int) -> dict:
        """Cross-check one generated version: every file still matches the manifest hash, the manifest and the frozen
        snapshot agree, and the workbook's Extracted sheet holds the snapshot's values. {"ok": bool, "problems": [...]}"""
        import hashlib, json
        from openpyxl import load_workbook
        out = self.root / f"v{v}"; problems = []
        try:
            man = json.loads((out / "Version_Manifest.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"ok": False, "problems": [f"v{v}: no readable Version_Manifest.json"]}
        for name, h in man["files"].items():
            p = out / name
            if not p.exists(): problems.append(f"{name} is missing")
            elif hashlib.sha256(p.read_bytes()).hexdigest() != h: problems.append(f"{name} changed after generation")
        snap = self.session.snapshots.get(v)
        if snap is None:
            problems.append(f"no frozen snapshot for v{v}")
        else:
            if man["snapshot_sha256"] != self.session._meta().get(v, {}).get("sha256"): problems.append("manifest and snapshot hash differ")
            if v in self.session.verify_snapshots(): problems.append("stored snapshot fails its integrity hash")
            for n, rec in man["fields"].items():
                sv = snap[n]["value"]
                if (None if sv is None else str(sv)) != rec["value"]: problems.append(f"manifest value of {n} differs from the snapshot")
        wp = out / "IPO_Working.xlsx"
        if wp.exists() and snap is not None:
            ws = load_workbook(wp)["Extracted"]
            for r in ws.iter_rows(min_row=2, values_only=True):
                n, val = r[0], r[1]
                sv = snap.get(n, {}).get("value")
                if sv is None: continue
                try: ok = abs(float(val) - float(sv)) < 1e-9
                except (TypeError, ValueError): ok = str(val) == str(sv)
                if not ok: problems.append(f"workbook {n}={val} but snapshot says {sv}")
        return {"ok": not problems, "problems": problems}

    def outputs_status(self) -> dict:
        """Are the downloadable outputs the ones for the current state of the case? Stale = nothing generated yet, or
        the case has moved on (a correction opened a newer version) since the latest outputs were built."""
        latest = max(self.version_outputs) if self.version_outputs else None
        cur = self.session.version if self.session else None
        stale = bool(self.session) and (latest is None or latest < cur or self.session.is_stale())
        return dict(outputs_version=latest, current_version=cur, stale=stale)
