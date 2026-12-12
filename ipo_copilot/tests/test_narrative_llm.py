"""Narrative LLM wiring: prompt hygiene, retry-with-feedback, guard, audit, context privacy, factory."""
import fitz
from decimal import Decimal as D
from types import SimpleNamespace as NS
from fastapi.testclient import TestClient
from app.api import main
from app.core.models import ExtractedField, ValidationStatus as V
from app.generate import narrative as nv
from app.generate.ic_note import build_note, completeness
from app.llm_factory import get_narrator, llm_status
from app.pipeline import Case


class FakeClient:
    """Stands in for anthropic.Anthropic: records every request, replies from a script."""
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []
        self.messages = NS(create=self._create)
    def _create(self, **kw):
        self.calls.append(kw); return NS(content=[NS(text=self.replies.pop(0))])


def F(n, v, unit="INR"):
    return ExtractedField(name=n, value=v, unit=unit, doc_id="rhp-001", page=1, status=V.VERIFIED, confidence=.97)


def test_prompt_has_placeholder_names_and_public_context_but_never_values():
    client = FakeClient(["Upper band is {price_band_upper}."])
    llm = nv.AnthropicNarrative(client=client)
    rec = {"price_band_upper": "7,77,777 INR"}                              # distinctive value that must never leak
    out, note = nv.draft_section_ex(llm, "Issue", ["price_band_upper"], rec, context="[p1] The company makes widgets.")
    assert out == "Upper band is 7,77,777 INR." and note == "accepted"
    sent = client.calls[0]
    blob = sent["system"] + sent["messages"][0]["content"]
    assert "{price_band_upper}" in blob and "777" not in blob               # names yes, values no
    assert "widgets" in blob and "Never recommend" in blob and sent["model"] == "claude-sonnet-5-5"


def test_retry_with_feedback_then_accept_and_then_give_up():
    client = FakeClient(["Revenue grew 45% last year.", "Revenue grew steadily, reaching {revenue}."])
    out, note = nv.draft_section_ex(nv.AnthropicNarrative(client=client), "Fin", ["revenue"], {"revenue": "500 INR"})
    assert out == "Revenue grew steadily, reaching 500 INR." and note == "accepted after 1 retry"
    assert "rejected" in client.calls[1]["messages"][0]["content"] and "45" in client.calls[1]["messages"][0]["content"]
    bad = FakeClient(["Grew 45%.", "Still 45 percent."])
    out, note = nv.draft_section_ex(nv.AnthropicNarrative(client=bad), "Fin", [], {})
    assert out is None and note.startswith("rejected by guard")             # nothing unvalidated escapes


def test_guard_blocks_magnitude_words_and_decision_language():
    for text in ["Revenue is several crore.", "Sales doubled.", "We recommend subscribing.", "You should invest now.",
                 "A strong buy.", "Margins are 12 percent."]:
        assert nv.guard(text), text
    assert nv.guard("The company designs thermal imaging systems for defence customers in FY26.") == []


def test_llm_failure_leaves_section_empty_not_broken():
    class Boom:
        def draft(self, *a, **k): raise ConnectionError("down")
    out, note = nv.draft_section_ex(Boom(), "x", [], {})
    assert out is None and note == "LLM call failed: ConnectionError"


def test_build_note_only_offers_placeholders_with_values_and_passes_context():
    seen = []
    class Spy:
        def draft(self, title, ph, context=None, feedback=None):
            seen.append((title, list(ph), context)); return "Narrative."
    sec = build_note("mainboard", [F("price_band_upper", D(700))], [], [], None, Spy(),
                     context_for=lambda s: f"ctx:{s}" if s in ("Our Business", "Risk Factors") else None)
    by = {t: (p, c) for t, p, c in seen}
    assert by["Executive Summary"] == (["price_band_upper"], None)          # post_issue_mcap has no value: not offered
    assert by["Strengths"] == ([], "ctx:Our Business") and by["Risks"] == ([], "ctx:Risk Factors")
    assert "Anchor Assessment" not in by                                   # no placeholders with values, no context: no call
    assert {s.key: s.narrative for s in sec}["strengths"] == "Narrative."


def test_completeness_rises_with_narrative():
    f = [F("price_band_upper", D(700))]
    class L:
        def draft(self, t, p, context=None, feedback=None): return "Text."
    without = completeness(build_note("mainboard", f, [], [], None, None))
    with_llm = completeness(build_note("mainboard", f, [], [], None, L(), context_for=lambda s: "ctx"))
    assert with_llm > without


def test_factory_is_off_by_default_and_never_leaks_key():
    assert get_narrator({}) is None and get_narrator({"IPO_LLM": "anthropic"}) is None          # no key -> off
    st = llm_status({"IPO_LLM": "anthropic", "ANTHROPIC_API_KEY": "sk-secret", "IPO_LLM_BASE_URL": "https://llm.internal"})
    assert st == dict(enabled=True, provider="anthropic", model="claude-sonnet-5-5", has_key=True, private_endpoint=True)
    assert "sk-secret" not in str(st)
    n = get_narrator({"IPO_LLM": "anthropic", "ANTHROPIC_API_KEY": "k", "IPO_LLM_MODEL": "m1"})
    assert isinstance(n, nv.AnthropicNarrative) and n.model == "m1"


def _rhp(path, public=True):
    d = fitz.open()
    for t, body in [("Basic Terms of the Offer", "Cap price 700"), ("Our Business", "We design thermal imaging cameras for defence."),
                    ("Risk Factors", "Customer concentration is a risk.")]:
        p = d.new_page(); p.insert_text((72, 72), f"{t}\n{body}")
    d.set_toc([[1, "Basic Terms of the Offer", 1], [1, "Our Business", 2], [1, "Risk Factors", 3]])
    d.save(str(path))


def test_pipeline_end_to_end_logs_ai_to_audit_and_respects_confidentiality(tmp_path):
    f = tmp_path / "rhp.pdf"; _rhp(f)
    c = Case("n1", "mainboard", tmp_path / "case")
    c.registry.register(f, "rhp", "issuer"); c.extract(None)
    ctx = c.context_for("Our Business")
    assert "thermal imaging" in ctx and ctx.startswith("[p2]") and c.context_for("Nonexistent") is None
    client = FakeClient(["The company designs imaging systems."] * 9 + ["Rate is {price_band_upper}."] * 3)
    out = c.generate("rev", nv.AnthropicNarrative(model="test-model", client=client))
    rows = c.session.audit_rows(__import__("app.core.models", fromlist=["Role"]).Role.APPROVER)
    ai = [r for r in rows if r["action"] == "ai_narrative"]
    assert ai and all(r["reviewer"] == "ai:test-model" and r["rationale"] for r in ai)
    assert any(r["field"] == "section:strengths" for r in ai)
    assert c.completeness > 0
    # internal documents never become narrative context
    c.registry.docs[c.rhp_id].confidentiality = __import__("app.core.models", fromlist=["Confidentiality"]).Confidentiality.CONFIDENTIAL
    assert c.context_for("Our Business") is None


def test_api_generate_uses_narrator_and_status_endpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "cases"); main.CASES.clear()
    f = tmp_path / "rhp.pdf"; _rhp(f)
    H = {"X-User": "t", "X-Role": "reviewer"}; c = TestClient(main.app)
    assert c.get("/llm/status", headers=H).json()["enabled"] is False
    c.post("/cases?case_id=z", headers=H)
    c.post("/cases/z/documents", data={"doc_type": "rhp", "source_owner": "i"}, files={"file": ("r.pdf", f.read_bytes())}, headers=H)
    c.post("/cases/z/extract", headers=H)
    assert c.post("/cases/z/generate", headers=H).json()["ai_narrative"] is False
    monkeypatch.setattr(main, "get_narrator", lambda: nv.AnthropicNarrative(client=FakeClient(["Company text."] * 20)))
    r = c.post("/cases/z/generate", headers=H).json()
    assert "IC_Note.docx" in r["files"]
    assert any(a["action"] == "ai_narrative" for a in c.get("/cases/z/audit", headers=H).json())
