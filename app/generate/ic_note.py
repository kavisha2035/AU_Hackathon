"""IC note: sections from template config; every item labelled FACT / CALC / AI NARRATIVE with source+page.
Recommendation is left for the human. Missing data marks N/A, never breaks other sections."""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
import yaml
from app.calc.provenance import field_trust
from app.core.models import CalculatedMetric, ComplianceTest, ExtractedField, Label, ValidationStatus as V
from typing import Callable
from app.generate.narrative import NarrativeLLM, draft_section_ex, fmt

HUMAN = "[To be completed by reviewer]"


@dataclass
class Item:
    label: Label; text: str; source: str = ""


@dataclass
class Section:
    key: str; title: str; items: list[Item] = field(default_factory=list)
    narrative: str | None = None; narrative_note: str = ""; reviewer_status: str = "pending"
    @property
    def populated(self) -> bool:
        # an item only counts if it carries data: ": N/A" (fact or calc) and "N/A for this IPO type" do not
        return any(i.label != Label.PENDING and ": N/A" not in i.text and "N/A for this IPO type" not in i.text
                   for i in self.items) or bool(self.narrative)


def load_template(ipo_type: str, path="config/ic_note_template.yaml") -> dict:
    return yaml.safe_load(open(path, encoding="utf-8"))[ipo_type]


UNVERIFIED_TAG = " [UNVERIFIED: low confidence, check source before relying on it]"
TAGS = {Label.FACT: "FACT", Label.CALC: "CALC", Label.NARRATIVE: "AI", Label.PENDING: "PENDING REVIEWER"}
LEGEND = ("Labels: [FACT] extracted from source; [CALC] system calculation; [AI] AI-generated narrative; "
          "[PENDING REVIEWER] placeholder a human must complete (not AI-generated). Values marked UNVERIFIED are not confirmed "
          "against the source and are excluded from AI narrative. All outputs require human review. This draft makes no investment decision.")


def _trusted(f: ExtractedField, accepted: set[str]) -> bool:
    """A value may be stated as fact / given to the narrative only if it is verified against its source,
    reviewer-corrected with a supported citation, or explicitly accepted by a reviewer (same rule as calculation inputs)."""
    return field_trust(f, accepted)[0] != "unverified"


PCT_METRICS = {"ebitda_margin", "pat_margin", "revenue_growth", "pat_growth", "roe", "roce"}


def fmt_metric(m) -> str:
    """Ratios that are percentages are shown as 28.85%, not 0.29."""
    return f"{m.result * 100:,.2f}%" if m.metric in PCT_METRICS and m.result is not None else fmt(m.result, m.unit)


def build_records(fields: list[ExtractedField], metrics: list[CalculatedMetric], accepted: set[str] | None = None) -> dict[str, str]:
    r = {f.name: fmt(f.value, f.unit) for f in fields if f.value is not None and _trusted(f, accepted or set())}
    r.update({m.metric: fmt_metric(m) for m in metrics if m.result is not None and m.status != "unverified"})
    return r


def build_note(ipo_type: str, fields: list[ExtractedField], metrics: list[CalculatedMetric],
               tests: list[ComplianceTest], anchor: dict | None, llm: NarrativeLLM | None,
               extra_records: dict[str, str] | None = None,
               context_for: Callable[[str], str | None] | None = None, template_path="config/ic_note_template.yaml",
               accepted: set[str] | None = None, extras: dict | None = None, exposure: dict | None = None,
               proposal: list[dict] | None = None) -> list[Section]:
    tpl = load_template(ipo_type, template_path)
    F = {f.name: f for f in fields}; M = {m.metric: m for m in metrics}
    accepted = accepted or set()
    rec = {**build_records(fields, metrics, accepted), **(extra_records or {})}
    na_rules = set(tpl.get("na_rules", []))
    out = []
    for spec in tpl["sections"]:
        s = Section(spec["key"], spec["title"])
        if spec.get("human_only"):
            for r in proposal or []:
                s.items += proposal_items(r)
            s.items.append(Item(Label.PENDING, f"Recommendation / decision: {HUMAN}"))
            s.items.append(Item(Label.PENDING, f"Proposed amount / scenario chosen: {HUMAN}"))
            out.append(s); continue
        for n in spec["fields"]:
            f = F.get(n)
            if f is not None and f.status.value == "not_applicable":      # the document says it does not apply: not a gap, not 0
                s.items.append(Item(Label.FACT, f"{n}: NOT APPLICABLE (per the document)" + (": " + re.sub(r"^\S*\s", "", f.excerpt)[:140] if f.excerpt else ""),
                                    f"{f.doc_id} p{f.page}" if f.doc_id else None))
            elif f is None or f.value is None:
                s.items.append(Item(Label.FACT, f"{n}: N/A (MISSING: not found in the source documents)" if f is not None else f"{n}: N/A"))
            else:
                flag = "" if _trusted(f, accepted) else UNVERIFIED_TAG
                if f.unit_note and "confirm the unit" in f.unit_note:
                    flag += " [UNIT NOT CONFIRMED]"
                s.items.append(Item(Label.FACT, f"{n}: {fmt(f.value, f.unit)}" + (f" ({f.period})" if f.period else "") + flag,
                                    f"{f.doc_id} p{f.page}"))
        for n in spec["metrics"]:
            m = M.get(n)
            if m and m.result is not None:
                flag = f" [UNVERIFIED: {m.status_reason.removeprefix('UNVERIFIED because ')}]" if m.status == "unverified" else ""
                s.items.append(Item(Label.CALC, f"{'pe (upper band)' if n == 'pe' else n}: {fmt_metric(m) if m.unit != "INR" else fmt(m.result)}  [{m.formula}]{flag}", "system calculation"))
            else:
                why = (m.status_reason if m and m.status == "not_calculated" and m.status_reason else m.exception if m else None)
                s.items.append(Item(Label.CALC, f"{n}: N/A" + (f" ({why})" if why else ""), "system calculation"))
        if spec.get("pb_note") and M.get("price_to_book") is not None and M["price_to_book"].result is not None:
            s.items.append(Item(Label.CALC, f"price_to_book reconciliation: primary = RHP net worth basis ({fmt(M['price_to_book'].result)}x). "
                                "sample-method 2.65x (adds the offer-for-sale issue size to the net-worth denominator; shown for comparison only)",
                                "sample IC working; not recomputed"))
        if spec.get("anchor") and anchor:
            for k in ("top5_share_pct", "top10_share_pct", "domestic_institutional_pct", "mutual_fund_scheme_count", "anchor_share_of_qib_pct", "lockin_30d_pct", "lockin_90d_pct"):
                s.items.append(Item(Label.CALC, f"{k}: {fmt(anchor.get(k))}{'%' if k.endswith('_pct') and anchor.get(k) is not None else ''}", "anchor analysis"))
            for c, v in anchor["category_split_pct"].items():
                s.items.append(Item(Label.CALC, f"split_{c}: {fmt(v)}{'%' if v is not None else ''}", "anchor analysis"))
        if spec.get("extra"):
            s.items += extra_items(spec["extra"], extras or {}, exposure or {}, F)
        if spec.get("compliance"):
            for t in tests:
                na = t.rule_id in na_rules
                s.items.append(Item(Label.CALC, f"{t.rule_id}{' [' + t.scenario + ']' if t.scenario else ''} "
                                    f"(clause {t.clause or 'n/a'}): " + ("N/A for this IPO type" if na else
                                    f"{t.status.value.upper()}; actual {t.actual}; threshold {t.threshold}"
                                    + ("; policy not verified, result is NOT a conclusion" if t.note.startswith("BLOCKED") else "")),
                                    "policy engine"))
        avail = [p for p in spec["placeholders"] if p in rec]      # only placeholders that have a verified value
        ctx = context_for(spec["rhp_section"]) if (context_for and spec.get("rhp_section")) else None
        if llm and (avail or ctx):
            s.narrative, s.narrative_note = draft_section_ex(llm, spec["title"], avail, rec, ctx)
        if spec.get("rhp_section") and not s.narrative:      # no AI draft: say so, leave it to the reviewer
            s.items.append(Item(Label.PENDING, f"{spec['title']} narrative: {HUMAN} (no AI draft; source section: RHP '{spec['rhp_section']}')"))
        out.append(s)
    return out


def proposal_items(r: dict) -> list[Item]:
    """CALC lines for one bid scenario: the arithmetic maximum and expected allotment, never a recommendation."""
    n = lambda x: f"{x:,.0f}"
    cr = lambda x: f"{x / Decimal(10) ** 7:,.2f}"
    tag = f"scenario {r['name']}: indicative maximum, not a decision"
    if r.get("max_shares") is None:
        return [Item(Label.CALC, f"{tag}: N/A (needs bid amount, upper price band and lot size)", "system calculation")]
    out = [Item(Label.CALC, f"{tag}: bid INR {cr(r['bid'])} cr at upper band {r['price']} / lot {n(r['lot'])} -> max shares {n(r['max_shares'])} "
                f"(value INR {cr(r['max_shares'] * r['price'])} cr)", "system calculation")]
    if r.get("allot_shares") is None:
        out.append(Item(Label.CALC, f"scenario {r['name']}: expected allotment N/A (enter the expected subscription multiple)", "system calculation"))
    else:
        h = f"; holding {r['allot_shares'] / r['post_issue_shares'] * 100:.4f}% of post-issue shares" if r.get("post_issue_shares") else ""
        out.append(Item(Label.CALC, f"scenario {r['name']}: expected allotment at {r['multiple']}x subscription: {n(r['allot_shares'])} shares, "
                        f"value INR {cr(r['allot_shares'] * r['price'])} cr{h} (indicative maximum, not a decision)", "system calculation"))
    return out


def _page(extras: dict, key: str) -> str:
    return f"rhp p{extras[key]}" if extras.get(key) else "rhp"


def extra_items(kind: str, ex: dict, exposure: dict, F: dict) -> list[Item]:
    """Items read from the RHP's lists and tables (FACT: printed text or figures, nothing summarised) and the exposure slide."""
    miss = lambda what: [Item(Label.FACT, f"{what}: N/A (MISSING: not found in the source documents)")]
    out: list[Item] = []
    if kind == "objects":
        o = ex.get("objects")
        out += [Item(Label.FACT, f"objects_of_the_offer: {o['text']}", f"rhp p{o['page']}")] if o else miss("objects_of_the_offer")
        out += [Item(Label.FACT, f"book_running_lead_manager: {b}", "rhp p2") for b in ex.get("brlms", [])] or miss("book_running_lead_managers")
    elif kind in ("strengths", "strategies"):
        hs = ex.get(kind) or []
        out += [Item(Label.FACT, f"{'strategy' if kind == 'strategies' else 'strength'}_{i}: {h}", _page(ex, kind + "_page")) for i, h in enumerate(hs, 1)] or miss(kind)
    elif kind == "peers":
        peers = ex.get("peers") or []
        for r in peers:
            nz = lambda k: "NA" if r.get(k) is None else r[k]
            out.append(Item(Label.FACT, f"peer {r['name']} ({r['basis']}): revenue {nz('revenue_inr_mn')} INR_mn; close price {nz('close_price')}; "
                            f"P/E {nz('pe')}; EPS basic {nz('eps_basic')}; EPS diluted {nz('eps_diluted')}; RoNW {nz('ronw_pct')}%; NAV {nz('nav')}",
                            f"rhp p{r['page']}"))
        if not peers:
            out += miss("peer_comparison")
    elif kind == "interim":
        label = " (three months ended 30 Jun 2026, NOT annualised; excluded from FY calculations)"
        for n, u in (("revenue_from_operations", "INR_mn"), ("ebitda", "INR_mn"), ("restated_pat", "INR_mn"), ("total_equity", "INR_mn (as at 30 Jun 2026)"),
                     ("return_on_net_worth_pct", "percent")):
            f = F.get(n + "_q1fy27")
            out.append(Item(Label.FACT, f"{n}_q1fy27: " + (f"{fmt(f.value, f.unit)}{label}" if f is not None and f.value is not None else "N/A (MISSING)"),
                            f"{f.doc_id} p{f.page}" if f is not None and f.value is not None else ""))
    elif kind == "exposure":
        if exposure.get("exposure_inr_cr") is not None:
            out.append(Item(Label.FACT, f"capital_market_exposure_existing: {fmt(exposure['exposure_inr_cr'])} INR cr"
                            + (f" as on {exposure['as_on']}" if exposure.get("as_on") else "") + " (CONFIDENTIAL)", f"{exposure.get('doc_id')} slide {exposure.get('slide')}"))
        for r in exposure.get("rows", []):
            out.append(Item(Label.FACT, f"{r['item']}: regulatory limit {r.get('regulatory_limit_pct')}%, internal limit {r.get('internal_limit_pct')}%, "
                            f"utilisation {r.get('utilisation_pct')}% (CONFIDENTIAL)", f"{exposure.get('doc_id')} slide {exposure.get('slide')}"))
        if not out:
            out += miss("exposure")
    return out


def completeness(sections: list[Section]) -> float:
    """Share of sections populated (human-only sections excluded)."""
    body = [s for s in sections if s.key != "recommendation"]
    return sum(s.populated for s in body) / len(body) * 100


def write_docx(sections: list[Section], path, title="IC Note (DRAFT)") -> None:
    from docx import Document
    d = Document(); d.add_heading(title, 0)
    d.add_paragraph(LEGEND)
    tag = TAGS
    for s in sections:
        d.add_heading(s.title, 1)
        for i in s.items:
            d.add_paragraph(f"[{tag[i.label]}] {i.text}" + (f"  (source: {i.source})" if i.source else ""))
        if s.narrative:
            d.add_paragraph(f"[AI] {s.narrative}")
        d.add_paragraph(f"Reviewer status: {s.reviewer_status}")
    d.save(str(path))


_PDF_MAP = {"\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u2022": "-", "\u20b9": "Rs ",
            "\u2265": ">=", "\u2264": "<=", "\u00a0": " ", "\u2026": "..."}


def pdf_safe(text: str) -> str:
    """The PDF's built-in font has no curly quotes, rupee sign etc. (they printed as '?'): use their plain equivalents.
    A character with no equivalent is shown as an accent-stripped letter if it has one, else left as is."""
    import unicodedata
    out = []
    for ch in text:
        if ch in _PDF_MAP:
            out.append(_PDF_MAP[ch])
        elif ord(ch) < 256:
            out.append(ch)
        else:
            base = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode()
            out.append(base or ch)
    return "".join(out)


def write_pdf(sections: list[Section], path, title="IC Note (DRAFT)") -> None:
    """Simple PDF via PyMuPDF (no Word/LibreOffice dependency). Lines are wrapped and paginated so nothing is cut off."""
    import fitz, textwrap
    raw = [title, LEGEND, ""]
    tag = TAGS
    for s in sections:
        raw += [s.title.upper()] + [f"[{tag[i.label]}] {i.text}" + (f" (src: {i.source})" if i.source else "") for i in s.items]
        if s.narrative: raw.append(f"[AI] {s.narrative}")
        raw.append("")
    lines = []
    for l in raw:
        lines += textwrap.wrap(pdf_safe(l), 105, subsequent_indent="    ") or [""]
    doc = fitz.open(); per = 62
    for k in range(0, len(lines), per):
        pg = doc.new_page()
        left = pg.insert_textbox(fitz.Rect(40, 40, 555, 810), "\n".join(lines[k:k + per]), fontsize=9)
        if left < 0:
            raise RuntimeError("IC note PDF page overflowed; text would have been cut off")
    doc.save(str(path)); doc.close()
