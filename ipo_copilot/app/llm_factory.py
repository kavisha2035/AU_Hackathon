"""Builds the narrative LLM from environment. Nothing is sent anywhere unless explicitly enabled.

IPO_LLM=anthropic            enable
ANTHROPIC_API_KEY=...        credentials
IPO_LLM_BASE_URL=...         private / no-retention endpoint (recommended)
IPO_LLM_MODEL=...            default claude-sonnet-5-5
"""
from __future__ import annotations
import os
from app.generate.narrative import AnthropicNarrative

DEFAULT_MODEL = "claude-sonnet-5-5"


def llm_status(env=None) -> dict:
    env = os.environ if env is None else env
    on = env.get("IPO_LLM", "").lower() == "anthropic"
    return dict(enabled=on, provider="anthropic" if on else None, model=env.get("IPO_LLM_MODEL", DEFAULT_MODEL) if on else None,
                has_key=bool(env.get("ANTHROPIC_API_KEY")), private_endpoint=bool(env.get("IPO_LLM_BASE_URL")))


def get_narrator(env=None):
    """None when disabled or unconfigured: generation then leaves AI narrative sections for the human."""
    env = os.environ if env is None else env
    st = llm_status(env)
    if not st["enabled"] or not st["has_key"]:
        return None
    kw = {"api_key": env["ANTHROPIC_API_KEY"]}
    if env.get("IPO_LLM_BASE_URL"):
        kw["base_url"] = env["IPO_LLM_BASE_URL"]
    return AnthropicNarrative(model=st["model"], **kw)


def get_extractor(env=None):
    """Field-extraction LLM, same switch as the narrator. None => table parser only.
    The extractor additionally refuses non-public documents (registry.llm_allowed)."""
    env = os.environ if env is None else env
    st = llm_status(env)
    if not st["enabled"] or not st["has_key"]:
        return None
    from app.extract.llm import AnthropicLLM
    kw = {"api_key": env["ANTHROPIC_API_KEY"]}
    if env.get("IPO_LLM_BASE_URL"):
        kw["base_url"] = env["IPO_LLM_BASE_URL"]
    return AnthropicLLM(model=st["model"], **kw)
