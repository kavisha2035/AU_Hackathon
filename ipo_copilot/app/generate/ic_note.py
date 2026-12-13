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


def build_records(fields: list[ExtractedField], metrics: list[CalculatedMetric], accepted: set[str] | None = None) -> dict[str, str]:
    r = {f.name: fmt(f.value, f.unit) for f in fields if f.value is not None and _trusted(f, accepted or set())}
    r.update({m.metric: fmt(m.result, m.unit) for m in metrics if m.result is not None and m.status != "unverified"})
    return r


def build_note(ipo_type: str, fields: list[ExtractedField], metrics: list[CalculatedMetric],
               tests: list[ComplianceTest], anchor: dict | None, llm: NarrativeLLM | None,
               extra_records: dict[str, str] | None = None,
               context_for: Callable[[str], str | None] | None = None, template_path="config/ic_note_template.yaml",
               accepted: set[str] | None = None) -> list[Section]:
    tpl = load_template(ipo_type, template_path)
    F = {f.name: f for f in fields}; M = {m.metric: m for m in metrics}
    accepted = accepted or set()
    rec = {**build_records(fields, metrics, accepted), **(extra_records or {})}
    na_rules = set(tpl.get("na_rules", []))
    out = []
    for spec in tpl["sections"]:
        s = Section(spec["key"], spec["title"])
        if spec.get("human_only"):
            s.items.append(Item(Label.PENDING, f"Recommendation: {HUMAN}"))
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
                s.items.append(Item(Label.CALC, f"{n}: {fmt(m.result)}  [{m.formula}]{flag}", "system calculation"))
            else:
                why = (m.status_reason if m and m.status == "not_calculated" and m.status_reason else m.exception if m else None)
                s.items.append(Item(Label.CALC, f"{n}: N/A" + (f" ({why})" if why else ""), "system calculation"))
        if spec.get("anchor") and anchor:
            for k in ("top5_share_pct", "top10_share_pct", "domestic_institutional_pct", "mutual_fund_scheme_count", "anchor_share_of_qib_pct", "lockin_30d_pct", "lockin_90d_pct"):
                s.items.append(Item(Label.CALC, f"{k}: {fmt(anchor.get(k))}", "anchor analysis"))
            for c, v in anchor["category_split_pct"].items():
                s.items.append(Item(Label.CALC, f"split_{c}: {fmt(v)}", "anchor analysis"))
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
        lines += textwrap.wrap(l, 105, subsequent_indent="    ") or [""]
    doc = fitz.open(); per = 62
    for k in range(0, len(lines), per):
        pg = doc.new_page()
        left = pg.insert_textbox(fitz.Rect(40, 40, 555, 810), "\n".join(lines[k:k + per]), fontsize=9)
        if left < 0:
            raise RuntimeError("IC note PDF page overflowed; text would have been cut off")
    doc.save(str(path)); doc.close()
