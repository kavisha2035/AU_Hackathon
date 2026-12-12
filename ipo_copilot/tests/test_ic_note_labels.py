"""IC note honesty: reviewer placeholders are not labelled AI; unverified values are flagged and never reach the narrative."""
from decimal import Decimal as D
from types import SimpleNamespace as NS

from docx import Document

from app.core.models import ComplianceTest, ExtractedField, Label, CheckStatus as S, ValidationStatus as V
from app.generate import narrative as nv
from app.generate.ic_note import build_note, write_docx, write_pdf


def F(n, v, st=V.VERIFIED, unit="INR", **kw):
    return ExtractedField(name=n, value=v, unit=unit, doc_id="rhp-001", page=3, status=st, confidence=.9, **kw)


class Spy(nv.NarrativeLLM if hasattr(nv, "NarrativeLLM") else object):
    def __init__(self): self.seen = []
    def draft(self, title, placeholders, context=None, feedback=None):
        self.seen.append(list(placeholders)); return "Upper band {price_band_upper}."


def sections(fields, **kw):
    return {s.key: s for s in build_note("mainboard", fields, [], [], None, kw.pop("llm", None), **kw)}


def test_reviewer_placeholders_are_pending_not_ai(tmp_path):
    sec = sections([F("price_band_upper", D(700))])
    items = sec["recommendation"].items
    assert items and all(i.label == Label.PENDING for i in items)
    assert all(i.label != Label.NARRATIVE for s in sec.values() for i in s.items)        # nothing item-level is AI without an LLM
    write_docx(list(sec.values()), tmp_path / "n.docx"); write_pdf(list(sec.values()), tmp_path / "n.pdf")
    paras = [p.text for p in Document(str(tmp_path / "n.docx")).paragraphs]
    rec = [p for p in paras if "To be completed by reviewer" in p]
    assert rec and all(p.startswith("[PENDING REVIEWER]") and "[AI]" not in p for p in rec)
    assert any("[PENDING REVIEWER] placeholder a human must complete" in p for p in paras)        # legend explains it
    import fitz
    txt = "".join(pg.get_text() for pg in fitz.open(str(tmp_path / "n.pdf")))
    assert "[PENDING REVIEWER]" in txt and "[AI] Recommendation" not in txt


def test_unverified_values_are_flagged_and_verified_are_not():
    sec = sections([F("price_band_upper", D(700)), F("price_band_lower", D(650), V.LOW_CONFIDENCE)])
    texts = {i.text.split(":")[0]: i.text for i in sec["executive_summary"].items}
    assert "UNVERIFIED" not in texts["price_band_upper"]
    assert "[UNVERIFIED" in texts["price_band_lower"]
    ok = sections([F("price_band_lower", D(650), V.LOW_CONFIDENCE)], accepted={"price_band_lower"})
    assert not any("UNVERIFIED" in i.text for i in ok["executive_summary"].items)           # reviewer accepted it
    cor = sections([F("price_band_lower", D(650), V.CORRECTED)])
    assert not any("UNVERIFIED" in i.text for i in cor["executive_summary"].items)


def test_unconfirmed_unit_is_flagged():
    f = F("fresh_issue_size", D(5), V.LOW_CONFIDENCE, unit="INR_cr", unit_note="no unit statement found on p3 or the preceding pages; confirm the unit")
    sec = sections([f])
    line = [i.text for i in sec["executive_summary"].items if i.text.startswith("fresh_issue_size")][0]
    assert "UNIT NOT CONFIRMED" in line and "UNVERIFIED" in line


def test_unverified_values_never_reach_the_narrative_inputs():
    spy = Spy()
    fields = [F("price_band_upper", D(700), V.LOW_CONFIDENCE), F("post_issue_shares", D(57282100), unit="shares")]
    sections(fields, llm=spy)
    seen = {p for call in spy.seen for p in call}
    assert "price_band_upper" not in seen and "post_issue_shares" in seen
    spy2 = Spy()
    sections(fields, llm=spy2, accepted={"price_band_upper"})
    assert "price_band_upper" in {p for call in spy2.seen for p in call}


def test_blocked_policy_results_say_they_are_not_conclusions():
    t = ComplianceTest(rule_id="MIN_MCAP", clause="TBD", threshold=">= 2000", actual=None, status=S.MANUAL_REVIEW,
                       note="BLOCKED (policy checksum mismatch or not set); computed pass.")
    sec = {s.key: s for s in build_note("mainboard", [], [], [t], None, None)}
    line = [i.text for i in sec["compliance_status"].items if "MIN_MCAP" in i.text][0]
    assert "clause TBD" in line and "NOT a conclusion" in line


def test_unsupported_numbers_in_narrative_are_rejected():
    class Bad:
        def draft(self, *a, **k): return "Revenue grew 45% to {price_band_upper}."
    sec = sections([F("price_band_upper", D(700))], llm=Bad())
    assert sec["executive_summary"].narrative is None and sec["executive_summary"].narrative_note.startswith("rejected")
