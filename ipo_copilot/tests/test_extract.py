from decimal import Decimal as D
from app.core.models import ValidationStatus as V
from app.extract.extractor import extract_field, exception_queue, load_fields
from app.extract.section_index import Section, build_index, build_index_from_text, pages_for
from app.ingest.parse import ParsedPage

SPEC = {"name": "post_issue_shares", "critical": True, "type": "number", "unit": "shares",
        "rhp_section": "Capital Structure", "aliases": ["post-offer paid-up"]}
TXT = "Post-offer paid-up equity 5,72,82,100 shares"


def parsed(txt=TXT, val="5,72,82,100"):
    return {5: ParsedPage(5, txt, "text", [[["Post-offer paid-up equity", val]]])}


IDX = [Section("Capital Structure", 5, 6)]


class FakeLLM:
    def __init__(self, r): self.r, self.seen = r, None
    def extract(self, f, d, pages): self.seen = pages; return self.r


def test_index_toc_and_pages():
    idx = build_index([(1, "Capital Structure", 5), (1, "Objects of the Offer", 9)], 20)
    assert idx[0].end == 8 and pages_for(idx, "capital structure") == [5, 6, 7, 8]
    assert pages_for(idx, "Nope") == []


def test_index_text_fallback():
    idx = build_index_from_text({1: "contents", 2: "CAPITAL STRUCTURE\nblah", 3: "x", 4: "OBJECTS OF THE OFFER\n"},
                                ["Capital Structure", "Objects of the Offer"])
    assert [(s.title, s.start, s.end) for s in idx] == [("Capital Structure", 2, 3), ("Objects of the Offer", 4, 4)]


def test_agree_verified_and_only_section_pages_sent():
    llm = FakeLLM({"value": "5,72,82,100", "page": 5, "excerpt": TXT})
    r = extract_field(SPEC, "rhp-001", parsed(), IDX, llm, True)
    assert r.status == V.VERIFIED and r.value == D(57282100) and r.confidence > 0.9 and r.page == 5
    assert list(llm.seen) == [5]


def test_mismatch_is_conflict_not_picked():
    llm = FakeLLM({"value": "5,72,82,101", "page": 5, "excerpt": "x"})
    r = extract_field(SPEC, "rhp-001", parsed(), IDX, llm, True)
    assert r.status == V.CONFLICT and r.value is None and len(r.candidates) == 2


def test_citation_failure_low_confidence():
    r = extract_field(SPEC, "d", parsed("unrelated text", "5,72,82,100"), IDX, None, True)
    # table value present on page? text lacks it, excerpt has it => still cited via table row
    assert r.status == V.VERIFIED
    llm = FakeLLM({"value": "999", "page": 5, "excerpt": "x"})
    p = {5: ParsedPage(5, "nothing", "text", [])}
    assert extract_field(SPEC, "d", p, IDX, llm, True).status == V.LOW_CONFIDENCE


def test_missing_never_fabricated_and_llm_blocked_for_internal():
    p = {5: ParsedPage(5, "nothing", "text", [])}
    llm = FakeLLM({"value": "1", "page": 5, "excerpt": "x"})
    r = extract_field(SPEC, "d", p, IDX, llm, llm_allowed=False)
    assert r.status == V.MISSING and r.value is None and llm.seen is None
    assert exception_queue([r])["missing_critical"] == ["post_issue_shares"]


def test_config_loads():
    assert all("rhp_section" in f or f.get("sources") for f in load_fields())
