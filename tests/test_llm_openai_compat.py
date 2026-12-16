import json
from app.llm_factory import get_extractor, get_narrator, llm_status
from app.llm_openai_compat import OpenAICompatClient

ENV = {"IPO_LLM": "openai_compat", "LLM_API_KEY": "k", "IPO_LLM_BASE_URL": "http://localhost:1/v1", "IPO_LLM_MODEL": "m"}


def test_factory_selects_openai_compat_and_extract_switch():
    st = llm_status(ENV)
    assert st["provider"] == "openai_compat" and st["has_key"] and st["model"] == "m"
    assert get_narrator(ENV) is not None and get_extractor(ENV) is not None
    assert get_extractor({**ENV, "IPO_LLM_EXTRACT": "off"}) is None and get_narrator({**ENV, "IPO_LLM_EXTRACT": "off"}) is not None
    assert get_narrator({**ENV, "IPO_LLM_BASE_URL": ""}) is None and get_narrator({"IPO_LLM": "openai_compat"}) is None   # needs key and endpoint


def test_client_call_shape(monkeypatch):
    import urllib.request, io
    seen = {}
    class R(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): pass
    def fake(req, timeout=0):
        seen["url"], seen["body"], seen["auth"] = req.full_url, json.loads(req.data), req.headers["Authorization"]
        return R(json.dumps({"choices": [{"message": {"content": " hello "}}]}).encode())
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    c = OpenAICompatClient("k", "http://x/v1/")
    out = c.messages.create(model="m", max_tokens=5, system="s", messages=[{"role": "user", "content": "q"}])
    assert out.content[0].text == " hello " and seen["url"] == "http://x/v1/chat/completions" and seen["auth"] == "Bearer k"
    assert seen["body"]["messages"][0] == {"role": "system", "content": "s"}
    from app.generate.narrative import AnthropicNarrative
    assert AnthropicNarrative(client=c).draft("T", [], None, None) == "hello"


def test_gemini_provider_uses_default_endpoint_and_model():
    env = {"IPO_LLM": "gemini", "GEMINI_API_KEY": "k"}
    st = llm_status(env)
    assert st["enabled"] and st["provider"] == "gemini" and st["has_key"] and st["model"] == "gemini-3.5-flash-lite"
    n = get_narrator(env)
    assert n is not None and n.client.base_url.endswith("/v1beta/openai")
    assert get_narrator({"IPO_LLM": "gemini"}) is None
