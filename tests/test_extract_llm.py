from decimal import Decimal as D
from app.core.models import ValidationStatus as V
from app.extract.extractor import extract_field
from app.llm_factory import get_extractor
from tests.test_extract import SPEC, IDX, TXT, parsed, FakeLLM


class Boom:
    def extract(self, *a): raise RuntimeError("provider down")


def test_llm_outage_falls_back_to_table_parser():
    r = extract_field(SPEC, "d", parsed(), IDX, Boom(), True)
    assert r.status == V.VERIFIED and r.value == D(57282100) and len(r.candidates) == 1


def test_llm_cites_page_never_sent_is_ignored():
    llm = FakeLLM({"value": "5,72,82,100", "page": 99, "excerpt": TXT})
    r = extract_field(SPEC, "d", parsed(), IDX, llm, True)
    assert [c["source"] for c in r.candidates] == ["table"]       # invented page: not a candidate


def test_llm_page_as_string_and_garbage():
    ok = extract_field(SPEC, "d", parsed(), IDX, FakeLLM({"value": "5,72,82,100", "page": "5", "excerpt": TXT}), True)
    assert len(ok.candidates) == 2 and ok.confidence > 0.9
    bad = extract_field(SPEC, "d", parsed(), IDX, FakeLLM({"value": "5,72,82,100", "page": "n/a"}), True)
    assert len(bad.candidates) == 1


def test_llm_only_unverifiable_value_is_low_confidence_not_verified():
    p = {5: parsed("nothing here", "")[5]}
    p[5].tables = []
    r = extract_field(SPEC, "d", p, IDX, FakeLLM({"value": "123", "page": 5, "excerpt": "x"}), True)
    assert r.status == V.LOW_CONFIDENCE


def test_factory_off_by_default_and_needs_key():
    assert get_extractor({}) is None
    assert get_extractor({"IPO_LLM": "anthropic"}) is None
    e = get_extractor({"IPO_LLM": "anthropic", "ANTHROPIC_API_KEY": "k", "IPO_LLM_MODEL": "m"})
    assert e is not None and e.model == "m"


# ---- batching: one call per section ----------------------------------------------------------
from app.extract.extractor import extract_all
from app.extract.section_index import Section
from app.extract.llm import AnthropicLLM
from app.ingest.parse import ParsedPage

SPECS = [
    {"name": "post_issue_shares", "type": "number", "rhp_section": "Capital Structure", "aliases": ["post-offer paid-up"], "critical": True},
    {"name": "public_shares", "type": "number", "rhp_section": "Capital Structure", "aliases": ["public"], "critical": False},
    {"name": "fresh", "type": "number", "rhp_section": "Objects", "aliases": ["fresh issue"], "critical": True},
]
PAGES = {5: ParsedPage(5, "Post-offer paid-up equity 5,72,82,100 shares public 60,00,000", "text", []),
         9: ParsedPage(9, "Fresh issue 1,200", "text", [])}
IDX2 = [Section("Capital Structure", 5, 6), Section("Objects", 9, 9)]


class Batch:
    def __init__(self, reply=None, boom=False): self.calls, self.reply, self.boom = [], reply or {}, boom
    def extract(self, *a): raise AssertionError("per-field call used although extract_batch exists")
    def extract_batch(self, items, pages):
        self.calls.append(([n for n, _ in items], sorted(pages)))
        if self.boom: raise RuntimeError("down")
        return self.reply


def test_one_call_per_section_not_per_field():
    llm = Batch({"post_issue_shares": {"value": "5,72,82,100", "page": 5, "excerpt": "x"},
                 "public_shares": {"value": "60,00,000", "page": 5, "excerpt": "y"},
                 "fresh": {"value": "1,200", "page": 9, "excerpt": "z"}})
    r = {x.name: x for x in extract_all(SPECS, "d", PAGES, IDX2, llm, True)}
    assert len(llm.calls) == 2 and llm.calls[0][0] == ["post_issue_shares", "public_shares"]
    assert r["post_issue_shares"].value == D(57282100) and r["post_issue_shares"].status == V.VERIFIED
    assert r["fresh"].value == D(1200) and r["public_shares"].value == D(6000000)


def test_batch_failure_or_partial_reply_never_fabricates_and_skips_nothing_else():
    r = {x.name: x for x in extract_all(SPECS, "d", PAGES, IDX2, Batch(boom=True), True)}
    assert all(x.status == V.MISSING and x.value is None for x in r.values())          # no tables here, LLM down
    part = {x.name: x for x in extract_all(SPECS, "d", PAGES, IDX2, Batch({"fresh": {"value": "1,200", "page": 9}}), True)}
    assert part["fresh"].value == D(1200) and part["post_issue_shares"].status == V.MISSING


def test_batch_not_used_for_internal_documents():
    llm = Batch()
    extract_all(SPECS, "d", PAGES, IDX2, llm, False)
    assert llm.calls == []


def test_anthropic_batch_parses_and_drops_unknown_fields():
    class Msg:  # fake SDK
        def __init__(s, t): s.content = [type("B", (), {"text": t})()]
    class Cl:
        class messages:
            @staticmethod
            def create(**k): return Msg('noise {"a": {"value": "1", "page": 2, "excerpt": "q"}, "b": {"value": null}, "zzz": {"value": "9"}} tail')
    llm = AnthropicLLM.__new__(AnthropicLLM); llm.client, llm.model = Cl, "m"
    assert llm.extract_batch([("a", "x"), ("b", "y")], {2: "t"}) == {"a": {"value": "1", "page": 2, "excerpt": "q"}, "b": None}
    Cl.messages.create = staticmethod(lambda **k: Msg("not json"))
    assert llm.extract_batch([("a", "x")], {2: "t"}) == {}
