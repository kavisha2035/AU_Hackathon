"""Dual extraction with citation verification. Never averages or auto-picks on mismatch,
never fabricates missing fields."""
from __future__ import annotations
from decimal import Decimal
import yaml
from app.core.models import ExtractedField, ValidationStatus as V
from app.core.verify import citation_ok
from app.extract.llm import LLMClient
from app.extract.section_index import Section, pages_for
from app.extract.table_parser import find_in_tables, parse_number
from app.ingest.parse import ParsedPage

CONF_VERIFIED, CONF_SINGLE, CONF_LOW = 0.97, 0.80, 0.40


def load_fields(path="config/mandatory_fields.yaml") -> list[dict]:
    return yaml.safe_load(open(path, encoding="utf-8"))["fields"]


def _as_value(spec, raw):
    if spec.get("type", "number") == "number":
        if isinstance(raw, Decimal): return raw
        return parse_number(str(raw))
    return None if raw is None else str(raw)


def extract_field(spec: dict, doc_id: str, parsed: dict[int, ParsedPage], index: list[Section],
                  llm: LLMClient | None, llm_allowed: bool, col: int | None = None,
                  prefetched: dict | None = None) -> ExtractedField:
    base = dict(name=spec["name"], unit=spec.get("unit"), period=spec.get("period"),
                doc_id=doc_id, critical=spec.get("critical", False))
    pages = [p for p in pages_for(index, spec["rhp_section"]) if p in parsed]
    if not pages:
        return ExtractedField(**base, status=V.MISSING, excerpt="section not found in index")
    sel = [parsed[p] for p in pages]

    cands = []
    col = spec.get("col", col)
    # A period-specific field uses an explicit `col`, else the column whose header names that period.
    # If neither identifies the year, the table parser abstains (a hit could be the wrong year).
    if spec.get("type", "number") == "number":
        for t in find_in_tables(sel, spec["aliases"], col, spec.get("period"))[:1]:
            cands.append({"source": "table", **t})
    if llm is not None and llm_allowed:   # public documents only
        try:
            if prefetched is not None:       # answered by a per-section batch call
                r = prefetched.get(spec["name"])
            else:
                r = llm.extract(spec["name"], ", ".join(spec["aliases"]), {p: parsed[p].text for p in pages})
        except Exception:      # provider outage / bad response: fall back to the table parser, never crash extraction
            r = None
        try:
            pg = int(r["page"]) if r and r.get("page") is not None else None
        except (TypeError, ValueError):
            pg = None
        # the cited page must be one we actually sent; otherwise the citation is invented
        if r and pg in pages and r.get("value") is not None:
            v = _as_value(spec, r["value"])
            if v is not None:
                cands.append({"source": "llm", "value": v, "page": pg, "excerpt": str(r.get("excerpt", ""))})
    serial = [{**c, "value": str(c["value"])} for c in cands]
    if not cands:
        return ExtractedField(**base, status=V.MISSING)

    if len(cands) == 2 and cands[0]["value"] != cands[1]["value"]:
        return ExtractedField(**base, status=V.CONFLICT, confidence=CONF_LOW, candidates=serial,
                              excerpt="table parser and LLM disagree")  # value left empty: reviewer decides
    c = cands[0] if len(cands) == 1 else cands[0]
    cited = citation_ok(c["value"], parsed[c["page"]].text) or \
        (c["source"] == "table" and citation_ok(c["value"], " ".join(c["excerpt"].split("|"))))
    if cited and len(cands) == 2:
        conf, st = CONF_VERIFIED, V.VERIFIED
    elif cited:
        conf, st = CONF_SINGLE, V.VERIFIED
    else:
        conf, st = CONF_LOW, V.LOW_CONFIDENCE   # reviewer sees page image
    return ExtractedField(**base, value=c["value"], page=c["page"], excerpt=c["excerpt"],
                          confidence=conf, status=st, candidates=serial)


def _batch_by_section(fields, parsed, index, llm) -> dict:
    """One LLM call per RHP section (all of that section's fields at once). A failed call yields no
    LLM answers for that section, so those fields fall back to the table parser; there is no per-field retry storm."""
    out: dict = {}
    for sec in dict.fromkeys(f["rhp_section"] for f in fields):
        pages = [p for p in pages_for(index, sec) if p in parsed]
        specs = [f for f in fields if f["rhp_section"] == sec]
        if not pages:
            continue
        try:
            res = llm.extract_batch([(f["name"], ", ".join(f["aliases"])) for f in specs], {p: parsed[p].text for p in pages})
        except Exception:                                   # noqa: BLE001
            res = {}
        out.update({f["name"]: (res or {}).get(f["name"]) for f in specs})
    return out


def extract_all(fields: list[dict], doc_id, parsed, index, llm, llm_allowed) -> list[ExtractedField]:
    pre = _batch_by_section(fields, parsed, index, llm) if (llm is not None and llm_allowed and hasattr(llm, "extract_batch")) else None
    return [extract_field(s, doc_id, parsed, index, llm, llm_allowed, prefetched=pre) for s in fields]


def exception_queue(records: list[ExtractedField]) -> dict:
    return {
        "conflicts": [r.name for r in records if r.status == V.CONFLICT],
        "low_confidence": [r.name for r in records if r.status == V.LOW_CONFIDENCE],
        "missing_critical": [r.name for r in records if r.status == V.MISSING and r.critical],
        "missing_non_critical": [r.name for r in records if r.status == V.MISSING and not r.critical],
    }
