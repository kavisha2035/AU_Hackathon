"""Reviewer workflow, versioning and audit. Source records are NEVER mutated: corrections live in an
overlay, every action is an AuditEvent, and each version keeps a frozen snapshot for diffs."""
from __future__ import annotations
import csv, json
from datetime import datetime, timezone
from pathlib import Path
from app.core.access import Forbidden, mask, require
from app.core.models import AuditEvent, Confidentiality, ExtractedField, Role, ValidationStatus as V


class ReviewError(Exception):
    pass


class UnknownField(KeyError):
    """Field name not in this case (API maps it to 404)."""


class ReviewSession:
    def __init__(self, case_id: str, source: list[ExtractedField], required_approvals: int = 1):
        self.case_id = case_id
        self.required_approvals = max(1, int(required_approvals))   # distinct approvers needed per version
        self.signoffs: dict[int, list[dict]] = {}
        self._source = {f.name: f.model_copy(deep=True) for f in source}      # frozen originals
        self.overlay: dict[str, dict] = {}      # field -> {value, reason, reviewer, ts, version}
        self.accepted: dict[str, str] = {}      # field -> reviewer
        self.comments: list[dict] = []
        self.events: list[AuditEvent] = []
        self.version = 1
        self.status = "draft"                   # draft | approved (for current version)
        self.snapshots: dict[int, dict] = {}
        self.approvals: dict[int, dict] = {}

    # ---- reads
    def original(self, name: str) -> ExtractedField:
        return self._source[name].model_copy(deep=True)

    def effective(self, name: str) -> ExtractedField:
        f = self.original(name)
        if name in self.overlay:
            o = self.overlay[name]
            f.value = o["value"]; f.status = V.CORRECTED
            c = o.get("citation")
            if c:   # reviewer-supplied source for a value the extractor could not source
                f.doc_id, f.page, f.excerpt = c["doc_id"], c["page"], c.get("excerpt") or f.excerpt
                f.confidence = 0.9 if c.get("verified") else 0.4
            if o.get("citation_ack"):
                a = o["citation_ack"]; f.citation_ack = f"{a['by']}: {a['reason']}"
        return f

    def needs_citation(self, name: str) -> bool:
        """A correction must cite a source when the original value had none (missing / no page)."""
        o = self._source[name]
        return o.value is None or not o.doc_id or not o.page

    def view(self, name: str, role: Role) -> ExtractedField:
        f = self.effective(name)
        f.value = mask(f.value, f.confidentiality, role)
        if not isinstance(f.value, type(None)) and f.value == "***MASKED***":
            f.excerpt = f.value
        return f

    def _log(self, actor, action, field=None, before=None, after=None, reason=None, role=None) -> AuditEvent:
        e = AuditEvent(actor=actor, action=action, timestamp=datetime.now(timezone.utc), field=field,
                       role=getattr(role, 'value', role),
                       before=None if before is None else str(before), after=None if after is None else str(after),
                       reason=reason, version=self.version)
        self.events.append(e); return e

    def _reopen_if_approved(self, actor, role=None):
        if self.status == "approved":           # changing an approved version starts a new draft
            self.version += 1; self.status = "draft"
            self._log(actor, "new_version_opened", reason="change after approval", role=role)
        elif self.signoffs.get(self.version):   # any change invalidates sign-offs already given on this draft
            self.signoffs[self.version] = []
            self._log(actor, "signoffs_reset", reason="field changed after partial sign-off", role=role)

    # ---- actions
    def accept(self, name, reviewer: str, role: Role) -> AuditEvent:
        require(role, "accept"); self._visible(name, role)
        f = self.effective(name)
        if f.value is None and f.status != V.NOT_APPLICABLE:
            raise ReviewError("cannot accept a field with no value; correct it or leave it missing")
        self.accepted[name] = reviewer
        return self._log(reviewer, "accept", name, f.value, f.value, role=role)

    def correct(self, name, new_value, reviewer: str, role: Role, reason: str,
                citation: dict | None = None) -> AuditEvent:
        """citation: {doc_id, page, excerpt?, verified?}. Required when the field had no source."""
        require(role, "correct"); self._visible(name, role)
        if not reason or not reason.strip():
            raise ReviewError("a reason is required for any correction")
        if citation is not None and (not citation.get("doc_id") or not citation.get("page")):
            raise ReviewError("citation needs both a document and a page")
        if citation is None and self.needs_citation(name):
            raise ReviewError(f"{name} has no source: cite a document and page for the corrected value")
        self._reopen_if_approved(reviewer, role)
        before = self.effective(name).value
        self.overlay[name] = dict(value=new_value, reason=reason.strip(), reviewer=reviewer, citation=citation,
                                  ts=datetime.now(timezone.utc).isoformat(), version=self.version)
        self.accepted.pop(name, None)
        ev = self._log(reviewer, "correct", name, before, new_value, reason.strip(), role=role)
        if citation:
            ev.reason = f"{reason.strip()} [source: {citation['doc_id']} p{citation['page']}" \
                        f"{'' if citation.get('verified') else ', value not found on page'}]"
        return ev

    def acknowledge_citation(self, name, reviewer: str, role: Role, rationale: str) -> AuditEvent:
        """Clear the approval block on an unverified citation. Needs a rationale and a second person
        (not the one who made the correction)."""
        require(role, "acknowledge_citation"); self._visible(name, role)
        o = self.overlay.get(name)
        if not o or not o.get("citation") or o["citation"].get("verified"):
            raise ReviewError("no unverified citation on this field")
        if not rationale or not rationale.strip():
            raise ReviewError("a rationale is required to acknowledge an unverified citation")
        if reviewer == o["reviewer"]:
            raise ReviewError("the citation must be acknowledged by someone other than the reviewer who made the correction")
        self._reopen_if_approved(reviewer, role)
        o["citation_ack"] = dict(by=reviewer, reason=rationale.strip(), ts=datetime.now(timezone.utc).isoformat())
        c = o["citation"]
        return self._log(reviewer, "acknowledge_unverified_citation", name, reason=f"{rationale.strip()} [source: {c['doc_id']} p{c['page']}]", role=role)

    def comment(self, name, reviewer: str, role: Role, text: str) -> AuditEvent:
        require(role, "comment"); self._visible(name, role)
        self.comments.append(dict(field=name, by=reviewer, text=text, version=self.version))
        return self._log(reviewer, "comment", name, reason=text, role=role)

    def record_event(self, e: AuditEvent) -> None:
        """Attach events from other modules (e.g. conflict resolution)."""
        e.version = self.version; self.events.append(e)

    def regenerate(self, actor: str, role=None) -> dict:
        """Freeze the effective values for the current version; outputs are built from this snapshot."""
        snap = {n: self.effective(n).model_dump(mode="json") for n in self._source}
        self.snapshots[self.version] = snap
        self._log(actor, "regenerate", reason=f"outputs regenerated as v{self.version}", role=role)
        return snap

    def approve(self, approver: str, role: Role, blockers: list[dict] | None = None) -> AuditEvent:
        require(role, "approve")
        open_hi = [b for b in (blockers or []) if b.get("status") == "open" and b.get("severity") in ("critical", "high")]
        if open_hi:
            raise ReviewError(f"{len(open_hi)} open critical/high exceptions block approval")
        if self.status == "approved":
            raise ReviewError(f"v{self.version} already approved")
        done = self.signoffs.setdefault(self.version, [])
        if any(x["by"] == approver for x in done):
            raise ReviewError(f"{approver} has already signed off v{self.version}; another approver is required")
        self.regenerate(approver, role)
        done.append(dict(by=approver, role=role.value, ts=datetime.now(timezone.utc).isoformat()))
        if len(done) < self.required_approvals:
            return self._log(approver, "approve_signoff", role=role,
                             reason=f"sign-off {len(done)} of {self.required_approvals} on v{self.version}")
        self.status = "approved"
        self.approvals[self.version] = dict(by=approver, ts=done[-1]["ts"], signed_by=[x["by"] for x in done])
        return self._log(approver, "approve", role=role, reason=f"v{self.version} approved by {', '.join(x['by'] for x in done)}")

    def diff(self, a: int, b: int) -> list[dict]:
        sa, sb = self.snapshots[a], self.snapshots[b]
        return [dict(field=n, v_from=a, before=sa[n]["value"], v_to=b, after=sb[n]["value"])
                for n in sa if sa[n]["value"] != sb[n]["value"]]

    def _visible(self, name, role):
        if name not in self._source:
            raise UnknownField(name)
        from app.core.access import can_view
        if not can_view(role, self._source[name].confidentiality):
            raise Forbidden(f"role {role.value} has no clearance for {name}")

    # ---- audit export
    def audit_rows(self, role: Role) -> list[dict]:
        require(role, "export_audit")
        rows = []
        for e in self.events:
            src = self._source.get(e.field) if e.field else None
            conf = src.confidentiality if src else Confidentiality.PUBLIC
            eff = self.effective(e.field) if src else None
            rows.append(dict(source_file=eff.doc_id if eff else "", page_section=eff.page if eff else "",
                             field=e.field or "", action=e.action,
                             original_value=mask(self._source[e.field].value, conf, role) if src else "",
                             before=mask(e.before, conf, role), after=mask(e.after, conf, role),
                             reviewer=e.actor, role=e.role or "", rationale=e.reason or "", timestamp=e.timestamp.isoformat(),
                             version=e.version))
        return rows

    def export_audit(self, path, role: Role) -> None:
        rows = self.audit_rows(role); path = Path(path)
        if path.suffix == ".json":
            path.write_text(json.dumps(rows, indent=2, default=str), encoding="utf-8")
        else:
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["version"]); w.writeheader(); w.writerows(rows)
