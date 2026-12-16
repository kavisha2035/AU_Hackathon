"""Mandatory-field coverage: python -m app.benchmark.coverage SPEC.yaml [--out DIR]
Reads config/field_coverage.yaml (problem-statement categories -> catalogue fields or documented gaps), runs the pipeline on the
documents listed in SPEC, and reports for every catalogue field its source document types, the cited document/page, and its
status for that document set: EXTRACTED, LOW_CONFIDENCE, CONFLICT, MISSING or NOT_APPLICABLE (kept separate; NOT_APPLICABLE is
never a gap). Concepts with no catalogue field are listed as NOT IMPLEMENTED with their reason."""
from __future__ import annotations
import argparse, json, shutil, tempfile
from datetime import datetime
from pathlib import Path
import yaml
from app.core.models import ValidationStatus as V
from app.extract.extractor import load_fields

MANIFEST = Path("config/field_coverage.yaml")
PERIODS = ("fy24", "fy25", "fy26")


def load_manifest(path: Path = MANIFEST) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["categories"]


def concept_fields(item: dict) -> list[str]:
    return list(item.get("fields", [])) + [f"{s}_{p}" for s in item.get("series", []) for p in PERIODS]


def check_manifest(specs: list[dict], manifest: dict) -> list[str]:
    """Problems with the manifest itself: unknown or duplicated fields, catalogue fields nobody lists, gaps without a reason."""
    errs, seen = [], {}
    names = {s["name"] for s in specs}
    for cat, items in manifest.items():
        for it in items:
            fl = concept_fields(it)
            if not fl and not it.get("gap"):
                errs.append(f"{cat}/{it['concept']}: neither fields nor a gap reason")
            if fl and it.get("gap"):
                errs.append(f"{cat}/{it['concept']}: both fields and gap")
            for f in fl:
                if f not in names:
                    errs.append(f"{cat}/{it['concept']}: unknown field {f}")
                if f in seen:
                    errs.append(f"{f} listed twice ({seen[f]} and {cat})")
                seen[f] = cat
    errs += [f"catalogue field {n} is not in the coverage manifest" for n in sorted(names - set(seen))]
    return errs


def sources_of(spec: dict) -> list[str]:
    """Where the catalogue says this field is read from."""
    out = []
    if spec.get("rhp_section"):
        sec = spec["rhp_section"]; out.append("rhp: " + (", ".join(sec) if isinstance(sec, list) else sec))
    out += sorted(spec.get("sources", {}))
    return out


def status_of(f) -> str:
    return {V.VERIFIED: "EXTRACTED", V.CORRECTED: "EXTRACTED (reviewer-corrected)", V.LOW_CONFIDENCE: "LOW_CONFIDENCE",
            V.CONFLICT: "CONFLICT", V.MISSING: "MISSING", V.NOT_APPLICABLE: "NOT_APPLICABLE"}[f.status]


def build(specs: list[dict], manifest: dict, fields: list) -> dict:
    by = {f.name: f for f in fields}; sp = {s["name"]: s for s in specs}
    rows, gaps = [], []
    for cat, items in manifest.items():
        for it in items:
            if it.get("gap"):
                gaps.append(dict(category=cat, concept=it["concept"], reason=it["gap"])); continue
            for n in concept_fields(it):
                f = by.get(n)
                rows.append(dict(category=cat, concept=it["concept"], field=n, sources=sources_of(sp[n]), status=status_of(f) if f else "ABSENT",
                                 value=None if f is None or f.value is None else str(f.value), unit=sp[n].get("unit"),
                                 doc=f.doc_id if f else None, page=f.page if f else None, confidence=f.confidence if f else None,
                                 note=None if f is None or f.status not in (V.MISSING, V.CONFLICT, V.NOT_APPLICABLE) else (f.excerpt or "")[:200]))
    return {"rows": rows, "gaps": gaps}


def summary(cov: dict) -> dict:
    out = {}
    for cat in dict.fromkeys(r["category"] for r in cov["rows"]):
        rs = [r for r in cov["rows"] if r["category"] == cat]
        c = {"fields": len(rs)}
        for st in ("EXTRACTED", "LOW_CONFIDENCE", "CONFLICT", "MISSING", "NOT_APPLICABLE"):
            c[st] = sum(1 for r in rs if r["status"].startswith(st))
        c["not_implemented_concepts"] = sum(1 for g in cov["gaps"] if g["category"] == cat)
        out[cat] = c
    return out


def render(cov: dict, summ: dict, title: str) -> str:
    L = [f"# {title}", "", "Status per catalogue field for the supplied document set. MISSING (looked for, not found or only a placeholder) and "
         "NOT_APPLICABLE (the document says the item does not apply) are reported separately; NOT_APPLICABLE is not a gap.", "",
         "| Category | Fields | Extracted | Low conf. | Conflict | MISSING | NOT_APPLICABLE | Concepts not implemented |", "|---|---|---|---|---|---|---|---|"]
    tot = dict.fromkeys(["fields", "EXTRACTED", "LOW_CONFIDENCE", "CONFLICT", "MISSING", "NOT_APPLICABLE", "not_implemented_concepts"], 0)
    for cat, c in summ.items():
        L.append(f"| {cat} | {c['fields']} | {c['EXTRACTED']} | {c['LOW_CONFIDENCE']} | {c['CONFLICT']} | {c['MISSING']} | {c['NOT_APPLICABLE']} | {c['not_implemented_concepts']} |")
        for k in tot: tot[k] += c[k]
    L.append(f"| **total** | {tot['fields']} | {tot['EXTRACTED']} | {tot['LOW_CONFIDENCE']} | {tot['CONFLICT']} | {tot['MISSING']} | {tot['NOT_APPLICABLE']} | {tot['not_implemented_concepts']} |")
    for cat in summ:
        L += ["", f"## {cat}", "", "| Field | Source (catalogue) | Cited (document p.page) | Value | Status |", "|---|---|---|---|---|"]
        # per-year series are shown once (FY26) when extracted; any year that is not extracted is always shown
        for r in (x for x in cov["rows"] if x["category"] == cat and (x["status"] != "EXTRACTED" or not x["field"].endswith(("_fy24", "_fy25")))):
            cite = f"{r['doc']} p{r['page']}" if r["doc"] and r["page"] else "-"
            val = (r["value"] or "-")[:48]
            L.append(f"| {r['field']} | {'; '.join(r['sources'])} | {cite} | {val} | {r['status']}{' — ' + r['note'] if r['note'] else ''} |")
        gs = [g for g in cov["gaps"] if g["category"] == cat]
        if gs:
            L += ["", "Not implemented:"] + [f"- **{g['concept']}**: {g['reason']}" for g in gs]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("spec", type=Path); ap.add_argument("--out", type=Path, default=Path("benchmark/out_coverage"))
    a = ap.parse_args(argv)
    from app.core.models import Confidentiality
    from app.pipeline import Case
    specs = load_fields(); manifest = load_manifest()
    bad = check_manifest(specs, manifest)
    if bad:
        print("manifest problems:\n  " + "\n  ".join(bad)); return 2
    spec = yaml.safe_load(a.spec.read_text(encoding="utf-8")); base = a.spec.parent
    work = Path(tempfile.mkdtemp(prefix="ipocov_"))
    try:
        case = Case(spec.get("case_id", "coverage"), spec.get("ipo_type", "mainboard"), work)
        for d in spec["documents"]:
            case.registry.register(base / d["path"], d["doc_type"], d.get("owner", "benchmark"),
                                   Confidentiality(d["confidentiality"]) if d.get("confidentiality") else None,
                                   retrieved_at=datetime.fromisoformat(d["retrieved_at"]) if d.get("retrieved_at") else None)
        case.extract(None)
        cov = build(specs, manifest, case.fields); summ = summary(cov)
        cov["documents"] = [dict(doc_id=d.doc_id, type=d.doc_type, file=d.file_name) for d in case.registry.docs.values()]
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "coverage.json").write_text(json.dumps({"summary": summ, **cov}, indent=1, ensure_ascii=False), encoding="utf-8")
        (a.out / "coverage.md").write_text(render(cov, summ, f"Field coverage ({a.spec.name}: {len(cov['documents'])} document(s))"), encoding="utf-8")
        print(json.dumps(summ, indent=1))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
