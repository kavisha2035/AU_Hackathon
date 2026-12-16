"""AI narrative with placeholders. The LLM sees placeholder NAMES only, never values.
Code fills values from verified records; a number guard rejects stray figures."""
from __future__ import annotations
import re
from decimal import Decimal
from typing import Protocol
from app.core.verify import extract_numbers, fill_placeholders


class NarrativeLLM(Protocol):
    def draft(self, section_title: str, placeholders: list[str], context: str | None = None,
              feedback: str | None = None) -> str:
        """Return narrative containing {placeholder} tokens, never figures. `context` is PUBLIC offer-document
        text only. `feedback` lists why the previous attempt was rejected."""


class NumberGuardError(ValueError):
    pass


_SAFE = re.compile(r"\b(?:FY|Q[1-4])\s?\d{2,4}\b|\b(?:19|20)\d{2}\b", re.I)  # fiscal labels / years
# magnitude / ratio words are numbers in disguise; investment-decision language is never AI's to write
_NUMWORDS = re.compile(r"\b(?:hundreds?|thousands?|lakhs?|crores?|millions?|billions?|percent|per cent|"
                       r"double[ds]?|triple[ds]?|tripled|quadrupled)\b", re.I)
_DECISION = re.compile(r"\b(?:recommend\w*|should (?:invest|subscribe|apply|bid)|we advise|advis\w+ (?:to|investors)|"
                       r"strong buy|buy rating|worth investing|good investment)\b", re.I)


def guard(text_with_placeholders: str) -> list[str]:
    """Violations in LLM-written text (outside {placeholders}): figures, magnitude words, decision language."""
    bare = re.sub(r"\{[a-z0-9_]+\}", " ", text_with_placeholders)
    bare = _SAFE.sub(" ", bare)
    return ([str(n) for n in extract_numbers(bare)] + [m.group(0) for m in _NUMWORDS.finditer(bare)]
            + [m.group(0) for m in _DECISION.finditer(bare)])


def render(template: str, records: dict[str, str]) -> str:
    bad = guard(template)
    if bad:
        raise NumberGuardError(f"LLM narrative contains unsupported content: {bad}")
    return fill_placeholders(template, records)


def draft_section_ex(llm: NarrativeLLM, title: str, placeholders: list[str], records: dict[str, str],
                     context: str | None = None, retries: int = 1) -> tuple[str | None, str]:
    """Draft, validate, retry with feedback. Returns (filled narrative or None, audit note).
    None means the section is left for the human; nothing unvalidated is ever returned."""
    feedback, note = None, ""
    for attempt in range(retries + 1):
        try:
            text = llm.draft(title, placeholders, context, feedback)
        except Exception as e:                                       # noqa: BLE001  (network/API failure)
            return None, f"LLM call failed: {type(e).__name__}"
        try:
            out = render(text, records)
            return out, "accepted" if attempt == 0 else f"accepted after {attempt} retry"
        except (NumberGuardError, ValueError) as e:
            feedback, note = str(e), f"rejected by guard: {e}"
    return None, note


def draft_section(llm: NarrativeLLM, title: str, placeholders: list[str], records: dict[str, str]) -> str | None:
    return draft_section_ex(llm, title, placeholders, records, retries=0)[0]


SYSTEM = """You write short qualitative narrative for a bank's IPO appraisal note. Hard rules:
- Write 2 to 4 sentences. Plain, neutral, factual tone.
- NEVER write any number, percentage, amount, ratio, count or magnitude word (no hundred, crore, million, double...).
  Where a figure is needed, insert exactly one of the allowed placeholders in curly braces, e.g. {price_band_upper}.
  Use ONLY the placeholders you are given. Do not invent placeholders.
- Use only facts present in the provided context. If the context is missing or thin, say less. Never invent facts.
- Never recommend, advise, rate or suggest investing. The decision belongs to humans.
Return only the narrative text."""


def build_prompt(title: str, placeholders: list[str], context: str | None, feedback: str | None) -> str:
    """Prompt contains placeholder NAMES and public context only: no record values, no internal data."""
    parts = [f"Section: {title}",
             "Allowed placeholders: " + (", ".join("{" + p + "}" for p in placeholders) if placeholders else "(none: write no figures)")]
    if context:
        parts.append("Context (public offer document excerpts):\n" + context)
    if feedback:
        parts.append(f"Your previous attempt was rejected: {feedback}. Rewrite without those problems.")
    return "\n\n".join(parts)


class AnthropicNarrative:
    """Real narrative client. Point base_url at the private, no-retention endpoint in production."""
    def __init__(self, model: str = "claude-sonnet-5-5", client=None, **client_kwargs):
        if client is None:
            import anthropic
            client = anthropic.Anthropic(**client_kwargs)
        self.client, self.model = client, model

    def draft(self, section_title, placeholders, context=None, feedback=None) -> str:
        msg = self.client.messages.create(model=self.model, max_tokens=400, system=SYSTEM,
                                          messages=[{"role": "user", "content": build_prompt(section_title, placeholders, context, feedback)}])
        return msg.content[0].text.strip()


def fmt(v: Decimal | str | None, unit: str | None = None) -> str:
    if v is None:
        return "N/A"
    if isinstance(v, Decimal):
        s = f"{v:,.2f}".rstrip("0").rstrip(".") if v != v.to_integral() else f"{v:,.0f}"
        return f"{s} {unit}" if unit else s
    return str(v)
