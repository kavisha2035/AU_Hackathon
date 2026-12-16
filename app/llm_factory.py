"""Builds the narrative LLM from environment. Nothing is sent anywhere unless explicitly enabled.

IPO_LLM=anthropic            enable (or openai_compat: any OpenAI-compatible endpoint; key in LLM_API_KEY, base url in IPO_LLM_BASE_URL)
ANTHROPIC_API_KEY=...        credentials
IPO_LLM_EXTRACT=off          keep field extraction deterministic; only the narrative uses the LLM
IPO_LLM_BASE_URL=...         private / no-retention endpoint (recommended)
IPO_LLM_MODEL=...            default claude-sonnet-5-5 (gemini-3.5-flash-lite for gemini)
IPO_LLM=gemini               Google Gemini through its OpenAI-compatible endpoint; key in GEMINI_API_KEY
"""
from __future__ import annotations
import os
from app.generate.narrative import AnthropicNarrative

DEFAULT_MODEL = "claude-sonnet-5-5"
GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"


def llm_status(env=None) -> dict:
    env = os.environ if env is None else env
    prov = env.get("IPO_LLM", "").lower()
    on = prov in ("anthropic", "openai_compat", "gemini")
    key = {"openai_compat": env.get("LLM_API_KEY"), "gemini": env.get("GEMINI_API_KEY")}.get(prov, env.get("ANTHROPIC_API_KEY"))
    model = env.get("IPO_LLM_MODEL", GEMINI_MODEL if prov == "gemini" else DEFAULT_MODEL)
    return dict(enabled=on, provider=prov if on else None, model=model if on else None,
                has_key=bool(key) and (prov != "openai_compat" or bool(env.get("IPO_LLM_BASE_URL"))),
                private_endpoint=bool(env.get("IPO_LLM_BASE_URL")))


def _client(env, st):
    """OpenAI-compatible client for provider openai_compat, else None (the Anthropic classes build their own)."""
    if st["provider"] == "gemini":
        from app.llm_openai_compat import OpenAICompatClient
        return OpenAICompatClient(env["GEMINI_API_KEY"], env.get("IPO_LLM_BASE_URL") or GEMINI_BASE_URL, timeout=120)
    if st["provider"] == "openai_compat":
        from app.llm_openai_compat import OpenAICompatClient
        return OpenAICompatClient(env["LLM_API_KEY"], env["IPO_LLM_BASE_URL"])
    return None


def get_narrator(env=None):
    """None when disabled or unconfigured: generation then leaves AI narrative sections for the human."""
    env = os.environ if env is None else env
    st = llm_status(env)
    if not st["enabled"] or not st["has_key"]:
        return None
    if (c := _client(env, st)) is not None:
        return AnthropicNarrative(model=st["model"], client=c)
    kw = {"api_key": env["ANTHROPIC_API_KEY"]}
    if env.get("IPO_LLM_BASE_URL"):
        kw["base_url"] = env["IPO_LLM_BASE_URL"]
    return AnthropicNarrative(model=st["model"], **kw)


def get_extractor(env=None):
    """Field-extraction LLM, same switch as the narrator. None => table parser only.
    The extractor additionally refuses non-public documents (registry.llm_allowed)."""
    env = os.environ if env is None else env
    st = llm_status(env)
    if not st["enabled"] or not st["has_key"] or env.get("IPO_LLM_EXTRACT", "").lower() == "off":
        return None
    from app.extract.llm import AnthropicLLM
    if (c := _client(env, st)) is not None:
        return AnthropicLLM(model=st["model"], client=c)
    kw = {"api_key": env["ANTHROPIC_API_KEY"]}
    if env.get("IPO_LLM_BASE_URL"):
        kw["base_url"] = env["IPO_LLM_BASE_URL"]
    return AnthropicLLM(model=st["model"], **kw)
