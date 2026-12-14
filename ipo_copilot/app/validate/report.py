"""Exception report: missing fields, conflicts, stale data, unsupported calcs,
low-confidence items, policy breaches."""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
from app.core.models import CalculatedMetric, CheckStatus, ComplianceTest, ExtractedField, ValidationStatus as V
from app.ingest.registry import Registry, SNAPSHOT_TYPES
from app.validate.conflicts import Conflict

HEAD = ["category", "item", "severity", "detail", "status"]


_NEEDS: dict[str, str] = {}


def _needs(name: str) -> str:
    """Document type(s) that can supply a field, from the catalogue: used to group missing fields by what is needed."""
    if not _NEEDS:
        from app.extract.extractor import load_fields
        for s in load_fields():
            _NEEDS[s["name"]] = " or ".join(dict.fromkeys((["rhp"] if s.get("rhp_section") else []) + list(s.get("sources", {})))) or "reviewer input"
    return _NEEDS.get(name, "reviewer input")


def build_report(fields: list[ExtractedField], conflicts: list[Conflict], reg: Registry | None,
                 metrics: list[CalculatedMetric], tests: list[ComplianceTest],
                 now: datetime | None = None, max_age_h: float = 24) -> list[dict]:
    rows = []
    for f in fields:
        if f.status == V.MISSING and "(nil)" in (f.excerpt or ""):
            rows.append(dict(category="nil_in_source", item=f.name, severity="critical" if f.critical else "non_critical",
                             detail="the source prints a nil ('-'), not stored as 0; a reviewer may enter 0 citing the page. " + f.excerpt, status="open"))
        elif f.status == V.MISSING:
            rows.append(dict(category="missing_field", item=f.name, severity="critical" if f.critical else "non_critical",
                             detail=f"needs: {_needs(f.name)}. not found; left empty" + (f" ({f.excerpt})" if f.excerpt else ""), status="open"))
        elif f.status == V.LOW_CONFIDENCE:
            rows.append(dict(category="low_confidence", item=f.name, severity="medium",
                             detail=f"conf {f.confidence:.2f}; {f.doc_id} p{f.page}; " + (f"UNIT: {f.unit_note}" if f.unit_note and "confirm the unit" in f.unit_note else "check page image"), status="open"))
        elif f.status == V.CORRECTED and f.confidence < 0.5:
            rows.append(dict(category="unverified_citation", item=f.name, severity="high",   # blocks approval
                             detail=f"reviewer-cited {f.doc_id} p{f.page}: value not found on that page",
                             status=f"acknowledged by {f.citation_ack}" if f.citation_ack else "open"))
        elif f.status == V.CONFLICT and any(c.field == f.name for c in conflicts):
            continue            # a cross-document disagreement is reported once, as the reviewable conflict below
        elif f.status == V.CONFLICT:
            rows.append(dict(category="extraction_mismatch", item=f.name, severity="high",
                             detail="table parser vs LLM: " + "; ".join(f"{c['source']}={c['value']}" for c in f.candidates),
                             status="open"))
    for c in conflicts:
        rows.append(dict(category="conflicting_value", item=c.field, severity="high",
                         detail="; ".join(f"{o.label or o.source_type}[{o.doc_id}"
                                          f"{' p' + str(o.page) if o.page else ''}]={o.value}" for o in c.observations),
                         status=f"resolved by {c.reviewer}: {c.chosen.doc_id}={c.chosen.value} ({c.rationale})"
                         if c.resolved else "open"))
    if reg:
        for d in reg.docs.values():
            if d.doc_type in SNAPSHOT_TYPES and d.retrieved_at is None:
                rows.append(dict(category="stale_market_data", item=d.file_name, severity="medium",
                                 detail="retrieval time not stated: freshness cannot be checked", status="open"))
            elif d.retrieved_at and reg.stale(d.doc_id, now, max_age_h):
                rows.append(dict(category="stale_market_data", item=d.file_name, severity="medium",
                                 detail=f"retrieved {d.retrieved_at:%Y-%m-%d %H:%M}, older than {max_age_h}h", status="open"))
    for m in metrics:
        if m.exception:
            rows.append(dict(category="unsupported_calculation", item=m.metric, severity="medium",
                             detail=f"{m.exception} ({m.formula})", status="open"))
    for t in tests:
        if t.status in (CheckStatus.FAIL, CheckStatus.MANUAL_REVIEW, CheckStatus.CONDITIONAL):
            rows.append(dict(category="policy_breach" if t.status == CheckStatus.FAIL else "policy_uncertain",
                             item=f"{t.rule_id}{' [' + t.scenario + ']' if t.scenario else ''}",
                             severity="high" if t.status == CheckStatus.FAIL else "medium",
                             detail=f"{t.status.value}: actual={t.actual} vs {t.threshold}. {t.note}", status="open"))
    order = {c: i for i, c in enumerate(dict.fromkeys(r["category"] for r in rows))}
    rows.sort(key=lambda r: (order[r["category"]], r["detail"].split(".")[0] if r["category"] == "missing_field" else ""))   # missing fields grouped by needed document
    return rows


def blocking(rows: list[dict]) -> bool:
    """True if any open high/critical item should stop an automated conclusion."""
    return any(r["status"] == "open" and r["severity"] in ("critical", "high") for r in rows)


def write_xlsx(rows: list[dict], path: str | Path) -> None:
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active; ws.title = "Exceptions"; ws.append(HEAD)
    for r in rows:
        ws.append([r[h] for h in HEAD])
    wb.save(str(path))
