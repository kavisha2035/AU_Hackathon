"""Dual extraction with citation verification. Never averages or auto-picks on mismatch,
never fabricates missing fields."""
from __future__ import annotations
from decimal import Decimal
import yaml
from app.core.models import ExtractedField, ValidationStatus as V
from app.core.verify import citation_ok
from app.extract.llm import LLMClient
from app.extract.multidoc import expand, to_value
from app.extract.section_index import Section, pages_for, section_names
from app.extract.table_parser import find_in_tables, parse_number
from app.extract.text_rows import find_in_text_rows, find_patterns
from app.extract.units import convert, detect_unit_near, is_money_unit
from app.calc.periods import label_months
from app.ingest.parse import ParsedPage

CONF_VERIFIED, CONF_SINGLE, CONF_LOW = 0.97, 0.80, 0.40
BATCH_SIZE = 20


def load_fields(path="config/mandatory_fields.yaml") -> list[dict]:
    """Field specs. `series` entries expand to one field per period: name `<name>_<period lower>` (revenue ... FY24 ->
    revenue_fy24), sharing section / aliases / unit. Names are unique (checked)."""
    cfg = yaml.safe_load(open(path, encoding="utf-8"))
    out = list(cfg.get("fields", []))
    for sr in cfg.get("series", []):
        base = {k: v for k, v in sr.items() if k not in ("periods", "name")}
        for per in sr["periods"]:
            out.append({**base, "name": f"{sr['name']}_{per.lower()}", "period": per})
    names = [f["name"] for f in out]
    dup = {n for n in names if names.count(n) > 1}
    if dup:
        raise ValueError(f"duplicate field names in catalogue: {sorted(dup)}")
    return out


def describe(spec: dict) -> str:
    """What the LLM is told about a field: aliases, plus the period and unit so it picks the right column."""
    d = ", ".join(spec["aliases"])
    if spec.get("period"):
        d += f"; fiscal period {spec['period']} (year ended March 31)"
    if spec.get("unit"):
        d += f"; expected unit {spec['unit']}"
    return d


def _as_value(spec, raw):
    if spec.get("type", "number") == "number":
        if isinstance(raw, Decimal): return raw
        if spec.get("nil_is_zero") and str(raw).strip().lower() in ("nil", "-", "—"):
            return Decimal(0)                      # the document states "Nil": a stated zero, not a gap
        return parse_number(str(raw))
    if spec.get("type") == "date":
        return None if raw is None else to_value(spec, str(raw))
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
    placeholder = na = nil_hit = None
    if spec.get("rules", True):          # rules: false => LLM-only field (no deterministic source is safe)
        # Rule sources in priority order; the first that yields a value is the rule candidate.
        for h in find_patterns(sel, [expand(p) for p in spec.get("patterns", [])]):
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
            for t in find_in_text_rows(sel, spec["aliases"], spec["period"], True)[:1]:
                if t.get("nil"):         # printed '-': a stated nil is NOT turned into 0; it stays missing, with the reason
                    nil_hit = t
                else:
                    cands.append({"source": "text_rows", **t})
        if not cands:
            na = next(iter(find_patterns(sel, spec.get("na_patterns", []))), None)
    if llm is not None and llm_allowed:   # public documents only
        try:
            if prefetched is not None:       # answered by a per-section batch call
                r = prefetched.get(spec["name"])
            else:
                r = llm.extract(spec["name"], describe(spec), {p: parsed[p].text for p in pages})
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
        if nil_hit:
            return ExtractedField(**base, status=V.MISSING, page=nil_hit["page"],
                                  excerpt=f"printed as '-' (nil) on p{nil_hit['page']}, not stored as 0: a reviewer may enter 0 citing that page. "
                                          f"Row: {nil_hit['excerpt']}")
        if placeholder:
            return ExtractedField(**base, status=V.MISSING,
                                  excerpt=f"not disclosed in the RHP ([●] placeholder), p{placeholder['page']}: {placeholder['excerpt']}")
        return ExtractedField(**base, status=V.MISSING)

    if len(cands) == 2 and cands[0]["value"] != cands[1]["value"]:
        return ExtractedField(**base, status=V.CONFLICT, confidence=CONF_LOW, candidates=serial,
                              excerpt="table parser and LLM disagree")  # value left empty: reviewer decides
    c = cands[0] if len(cands) == 1 else cands[0]
    if typ in ("text", "date"):          # the sentence was matched on that page by construction
        cited = c["source"] == "pattern"
    else:
        cited = (spec.get("nil_is_zero") and c["source"] == "pattern" and c["value"] == 0) or \
            citation_ok(c["value"], parsed[c["page"]].text) or \
            (c["source"] == "table" and citation_ok(c["value"], " ".join(c["excerpt"].split("|"))))
    if cited and len(cands) == 2:
        conf, st = CONF_VERIFIED, V.VERIFIED
    elif cited:
        conf, st = CONF_SINGLE, V.VERIFIED
    else:
        conf, st = CONF_LOW, V.LOW_CONFIDENCE   # reviewer sees page image
    value, src_unit, unit_note = c["value"], None, None
    if typ == "number" and is_money_unit(spec.get("unit")):
        # The configured unit is what downstream maths expects; the document states its own. Read it, convert
        # exactly, and never guess: ambiguous or missing unit statements go to a human.
        info = detect_unit_near({p: parsed[p].text for p in pages}, c["page"])
        if info.status == "ok":
            src_unit = info.unit
            if info.unit != spec["unit"]:
                value = convert(c["value"], info.unit, spec["unit"])
                unit_note = f"converted from {info.unit} (as printed) to {spec['unit']}"
        else:
            st, conf = V.LOW_CONFIDENCE, min(conf, CONF_LOW)
            unit_note = (f"ambiguous units on the page ({', '.join(info.found)}); confirm the unit" if info.status == "ambiguous"
                         else f"no unit statement found on p{c['page']} or the preceding pages; confirm the unit")
    pm, pb = None, None
    if typ == "number" and spec.get("period"):
        pm = c.get("period_months")                      # read from the column header of the matched cell
        pb = "header" if pm else None
        if pm is None:
            pm = label_months(spec["period"]); pb = "label" if pm else None
    return ExtractedField(**base, value=value, page=c["page"], excerpt=c["excerpt"], confidence=conf, status=st,
                          candidates=serial, source_unit=src_unit, unit_note=unit_note, period_months=pm, period_basis=pb)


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
        for i in range(0, len(specs), BATCH_SIZE):          # bounded prompt/answer size for big sections
            chunk = specs[i:i + BATCH_SIZE]
            try:
                res = llm.extract_batch([(f["name"], describe(f)) for f in chunk], {p: parsed[p].text for p in pages})
            except Exception:                               # noqa: BLE001
                res = {}
            out.update({f["name"]: (res or {}).get(f["name"]) for f in chunk})
    return out


def extract_all(fields: list[dict], doc_id, parsed, index, llm, llm_allowed, on_field=None) -> list[ExtractedField]:
    """on_field(done, total) is called before each field (it may raise to abort)."""
    pre = _batch_by_section(fields, parsed, index, llm) if (llm is not None and llm_allowed and hasattr(llm, "extract_batch")) else None
    out = []
    for k, s in enumerate(fields):
        if on_field:
            on_field(k, len(fields))
        out.append(extract_field(s, doc_id, parsed, index, llm, llm_allowed, prefetched=pre))
    if on_field:
        on_field(len(fields), len(fields))
    return out


def exception_queue(records: list[ExtractedField]) -> dict:
    return {
        "conflicts": [r.name for r in records if r.status == V.CONFLICT],
        "low_confidence": [r.name for r in records if r.status == V.LOW_CONFIDENCE],
        "missing_critical": [r.name for r in records if r.status == V.MISSING and r.critical],
        "missing_non_critical": [r.name for r in records if r.status == V.MISSING and not r.critical],
    }
