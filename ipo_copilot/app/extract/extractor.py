"""Dual extraction with citation verification. Never averages or auto-picks on mismatch,
never fabricates missing fields."""
from __future__ import annotations
from decimal import Decimal
import yaml
from app.core.models import ExtractedField, ValidationStatus as V
from app.core.verify import citation_ok
from app.extract.llm import LLMClient
from app.extract.section_index import Section, pages_for, section_names
from app.extract.table_parser import find_in_tables, parse_number
from app.extract.text_rows import find_in_text_rows, find_patterns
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
    pages = [p for p in pages_for(index, spec["rhp_section"]) if p in parsed]   # one title or a list of acceptable titles
    if not pages:
        return ExtractedField(**base, status=V.MISSING, excerpt="section not found in index")
    sel = [parsed[p] for p in pages]

    cands = []
    col = spec.get("col", col)
    typ = spec.get("type", "number")
    placeholder = na = None
    if spec.get("rules", True):          # rules: false => LLM-only field (no deterministic source is safe)
        # Rule sources in priority order; the first that yields a value is the rule candidate.
        for h in find_patterns(sel, spec.get("patterns", [])):
            if h["placeholder"]:
                placeholder = placeholder or h
                continue
            v = _as_value(spec, h["value"])
            if v is not None:
                cands.append({"source": "pattern", "value": v, "page": h["page"], "excerpt": h["excerpt"]}); break
        # A period field uses an explicit `col`, else the column whose header names that period. If neither
        # identifies the year the parsers abstain (a hit could be the wrong year).
        if typ == "number" and not cands and spec.get("tables", True):
            for t in find_in_tables(sel, spec["aliases"], col, spec.get("period"))[:1]:
                cands.append({"source": "table", **t})
        if typ == "number" and not cands and spec.get("period") and col is None:
            for t in find_in_text_rows(sel, spec["aliases"], spec["period"])[:1]:
                cands.append({"source": "text_rows", **t})
        if not cands:
            na = next(iter(find_patterns(sel, spec.get("na_patterns", []))), None)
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
    if typ == "text" and len(cands) == 2:
        cands = cands[:1]                # free text is never compared word-for-word: keep the sourced sentence
    serial = [{**c, "value": str(c["value"])} for c in cands]
    if not cands:
        if na:       # the document itself says the item does not apply: not a gap, and not a number
            return ExtractedField(**base, status=V.NOT_APPLICABLE, page=na["page"], excerpt=na["excerpt"], confidence=CONF_SINGLE)
        if placeholder:
            return ExtractedField(**base, status=V.MISSING,
                                  excerpt=f"not disclosed in the RHP ([●] placeholder), p{placeholder['page']}: {placeholder['excerpt']}")
        return ExtractedField(**base, status=V.MISSING)

    if len(cands) == 2 and cands[0]["value"] != cands[1]["value"]:
        return ExtractedField(**base, status=V.CONFLICT, confidence=CONF_LOW, candidates=serial,
                              excerpt="table parser and LLM disagree")  # value left empty: reviewer decides
    c = cands[0] if len(cands) == 1 else cands[0]
    if typ == "text":                    # the sentence was matched on that page by construction
        cited = c["source"] == "pattern"
    else:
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
    key = lambda f: tuple(section_names(f["rhp_section"]))
    for sec in dict.fromkeys(key(f) for f in fields):
        pages = [p for p in pages_for(index, list(sec)) if p in parsed]
        specs = [f for f in fields if key(f) == sec]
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
