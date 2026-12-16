"""Source-aware extraction from the offer documents other than the RHP.

A catalogue field may carry `sources: {<doc_type>: [regex, ...]}`. Every registered document of such a type is read
(page text only, deterministic: no LLM touches these documents), every hit becomes a candidate with its own document,
page, excerpt and confidence, and the candidates are combined by ONE rule that never picks silently:

  * no candidate anywhere             -> the RHP result stands (missing / not applicable / placeholder);
  * all candidates agree              -> value taken from the highest-authority source (RANK), all citations kept,
                                         two or more independent documents agreeing = higher confidence;
  * candidates disagree               -> status CONFLICT, no value; each candidate becomes an Observation so the
                                         existing conflict workflow lets a reviewer choose (RANK is only a hint).

Patterns are generic. Macros keep them readable and handle layout variants in one place:
  {num}  number with Western or Indian digit grouping, optional decimals, optional trailing footnote marks (* # † ‡ ^)
  {cur}  a currency prefix as printed (₹ / Rs. / INR / the glyph some PDFs substitute for ₹)
  {date} a calendar date ("October 15, 2026" or "15th October 2026"), compared as a date, not as text
  {wd}   an optional weekday ("Thursday, ")
Group 1 of every pattern is the value. No company names or figures live in this module."""
from __future__ import annotations
import re, unicodedata
from decimal import Decimal
from app.core.models import ExtractedField, ValidationStatus as V
from app.core.verify import citation_ok, parse_date
from app.extract.table_parser import parse_number
from app.ingest.parse import parse_pdf
from app.validate.conflicts import Observation, RANK

CONF_VERIFIED, CONF_SINGLE, CONF_LOW = 0.97, 0.80, 0.40
MACROS = {
    "{num}": r"([\d,]+(?:\.\d+)?)(?:\s?[*#†‡^]+)?",
    "{cur}": r"(?:₹|Rs\.?|INR|`)\s*",
    "{date}": r"([A-Za-z]+\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+,?\s+\d{4}|\d{1,2}-[A-Za-z]{3,9}-\d{4})",
    "{wd}": r"(?:[A-Za-z]+day,?\s*)?",
}
# document types this module reads; the RHP is handled by the section-based extractor
EXTERNAL_TYPES = ("prospectus", "basis_for_offer_price", "basis_of_allotment", "post_offer_report", "price_band_ad", "anchor_letter",
                  "market_snapshot")

# OCR of display typography (newspaper advertisements) often returns words with no spaces at all ("BID/OFFEROPENSON:THURSDAY,OCTOBER15,2026").
# The same patterns are therefore tried a second time, only where the strict pass found nothing in that document, with every literal space
# in the pattern optional and the date macro allowing a missing space.
MACROS_LOOSE = {**MACROS, "{date}": r"([A-Za-z]+\s*\d{1,2}(?:st|nd|rd|th)?,?\s*\d{4}|\d{1,2}(?:st|nd|rd|th)?\s*[A-Za-z]+,?\s*\d{4})"}


def expand(pattern: str, loose: bool = False) -> str:
    if loose:
        for k, v in MACROS_LOOSE.items():
            pattern = pattern.replace(k, v)
        return re.sub(r"(?<!\\) ", r"\\s*", pattern)
    for k, v in MACROS.items():
        pattern = pattern.replace(k, v)
    return pattern


def normalise_text(s: str) -> str:
    """Flatten whitespace and fold typographic ligatures (ﬁ, ﬀ ...) that PDFs embed in the text layer."""
    return " ".join(unicodedata.normalize("NFKC", s).split())


def to_value(spec: dict, raw: str):
    typ = spec.get("type", "number")
    if typ == "number":
        if spec.get("nil_is_zero") and raw.strip().lower() in ("nil", "-", "—"):
            return Decimal(0)                           # the document states "Nil": a stated zero, not a gap
        return parse_number(raw)
    if typ == "date":
        d = parse_date(re.sub(r"([A-Za-z])(\d)", r"\1 \2", raw))
        return d.isoformat() if d else None
    return raw.strip()


def read_pages(path, on_page=None) -> dict[int, str]:
    return {p.page: normalise_text(p.text) for p in parse_pdf(path, on_page=on_page)}


def hits(spec: dict, doc_type: str, pages: dict[int, str]) -> list[dict]:
    """All (value, page, excerpt) found in one document for one field. `[●]` placeholders are never values."""
    out, seen = [], set()
    pats = spec.get("sources", {}).get(doc_type, [])
    for loose in (False, True):
        if out:
            break                                   # the strict pass found it: the tolerant pass is only a fallback
        for pat in pats:
            out += _scan(spec, pat, pages, seen, loose)
    return out


def _scan(spec, pat, pages, seen, loose) -> list[dict]:
    out = []
    if True:
        rx = re.compile(expand(pat, loose), re.I)
        for pg, text in sorted(pages.items()):
            if pg > spec.get("first_pages", 10 ** 9):       # optional: the issuer's own statement sits in the opening pages
                break
            m = rx.search(text)
            if not m:
                continue
            raw = (m.group(1) if m.groups() else m.group(0)).strip()
            if "●" in raw:
                continue
            v = to_value(spec, raw)
            if v is None or (v, pg) in seen:
                continue
            seen.add((v, pg))
            nil = spec.get("nil_is_zero") and raw.strip().lower() in ("nil", "-", "—")     # "Nil" printed on that page is the citation
            ok = True if nil else citation_ok(v, text) if isinstance(v, Decimal) else True   # a date/text hit was matched on that page
            out.append({"value": v, "page": pg, "cited": ok, "excerpt": text[max(0, m.start() - 30):m.end() + 30]})
    return out


def _same(a, b) -> bool:
    return abs(a - b) == 0 if isinstance(a, Decimal) and isinstance(b, Decimal) else str(a).strip().lower() == str(b).strip().lower()


def combine(spec: dict, base: ExtractedField | None, cands: list[dict], searched: list[str]) -> ExtractedField:
    """cands: dicts with doc_id, doc_type, page, value, excerpt (RHP result included when it has a value)."""
    if base is not None and base.status == V.NOT_APPLICABLE:
        return base                                     # the offer document itself says the item does not apply
    if not cands:
        if base is not None:
            return base
        return ExtractedField(name=spec["name"], unit=spec.get("unit"), period=spec.get("period"), critical=spec.get("critical", False),
                              status=V.MISSING, excerpt="not found in: " + (", ".join(searched) or "no registered document of a type that carries it"))
    cands = sorted(cands, key=lambda c: (RANK.get(c["doc_type"], 99), c["doc_id"], c["page"]))
    shown = [{**c, "value": str(c["value"]), "source": "document"} for c in cands]
    head = dict(name=spec["name"], unit=spec.get("unit"), period=spec.get("period"), critical=spec.get("critical", False))
    distinct = []
    for c in cands:
        if not any(_same(c["value"], d["value"]) for d in distinct):
            distinct.append(c)
    if len(distinct) > 1:
        desc = "; ".join(f"{c['doc_type']} {c['doc_id']} p{c['page']} = {c['value']}" for c in cands)
        return ExtractedField(**head, status=V.CONFLICT, confidence=CONF_LOW, candidates=shown,
                              excerpt=f"documents disagree: {desc}. Highest-authority source (hint only, not applied): {cands[0]['doc_type']}")
    c = cands[0]
    typ = spec.get("type", "number")
    cited = c.get("cited", True)
    docs = {c2["doc_id"] for c2 in cands}
    conf, st = (CONF_VERIFIED, V.VERIFIED) if (cited and len(docs) > 1) else (CONF_SINGLE, V.VERIFIED) if cited else (CONF_LOW, V.LOW_CONFIDENCE)
    also = ", ".join(f"{x['doc_id']} p{x['page']}" for x in cands[1:])
    ex = c["excerpt"] + (f"  [also: {also}]" if also else "")
    return ExtractedField(**head, value=c["value"], doc_id=c["doc_id"], page=c["page"], excerpt=ex, confidence=conf, status=st, candidates=shown)


def extract_external(specs: list[dict], base: dict[str, ExtractedField], registry, rhp_id: str | None, progress=None):
    """Returns (fields in catalogue order, observations for every candidate of every multi-source field).
    `base` = results of the RHP extractor by field name (only fields that have an rhp_section)."""
    P = progress or (lambda stage, done, total: None)
    docs = [d for d in registry.docs.values() if d.doc_type in EXTERNAL_TYPES and any(
        d.doc_type in s.get("sources", {}) for s in specs)]
    texts = {}
    for k, d in enumerate(docs):
        P("other documents", k, len(docs))
        texts[d.doc_id] = read_pages(registry.path_of(d.doc_id))
    P("other documents", max(len(docs), 1), max(len(docs), 1))      # a stage with nothing to read still completes
    out, observations = [], []
    for s in specs:
        b = base.get(s["name"])
        if not s.get("sources"):
            out.append(b); continue
        cands = []
        if b is not None and b.value is not None and b.status in (V.VERIFIED, V.LOW_CONFIDENCE) and b.page:
            cands.append(dict(doc_id=b.doc_id, doc_type="rhp", page=b.page, value=b.value, excerpt=b.excerpt or "", cited=b.status == V.VERIFIED))
        elif b is not None and b.status == V.CONFLICT:
            out.append(b); continue                       # the RHP's own two readings already disagree: a human decides
        searched = []
        for d in docs:
            if d.doc_type not in s["sources"]:
                continue
            searched.append(f"{d.doc_type} {d.doc_id}")
            for h in hits(s, d.doc_type, texts[d.doc_id]):
                cands.append(dict(doc_id=d.doc_id, doc_type=d.doc_type, **h))
        f = combine(s, b, cands, searched)
        out.append(f)
        if len({c["doc_id"] for c in cands}) > 1 or f.status == V.CONFLICT:
            observations += [Observation(s["name"], c["value"], c["doc_type"], c["doc_id"], c["page"],
                                         label=registry.docs[c["doc_id"]].file_name if c["doc_id"] in registry.docs else "")
                             for c in cands]
    return out, observations
