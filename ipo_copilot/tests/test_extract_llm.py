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
