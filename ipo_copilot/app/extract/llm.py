"""LLM interface. Only PUBLIC text is ever passed in. The LLM returns structured JSON
for one field and never does arithmetic."""
from __future__ import annotations
import json
from typing import Protocol


class LLMClient(Protocol):
    def extract(self, field: str, description: str, pages: dict[int, str]) -> dict | None:
        """Return {"value": str|number, "page": int, "excerpt": str} or None if not found."""


PROMPT = """You extract one value from public IPO offer-document pages.
Field: {field} ({description}).
Return ONLY JSON: {{"value": <as printed>, "page": <page number>, "excerpt": <exact short quote>}}
or {{"value": null}} if absent. Do not calculate, infer, or round. Copy the value as printed.

{pages}"""


class AnthropicLLM:
    """Real client. Point base_url at a private/no-retention endpoint in production."""
    def __init__(self, model: str = "claude-sonnet-5-5", **client_kwargs):
        import anthropic
        self.client = anthropic.Anthropic(**client_kwargs); self.model = model

    def extract(self, field, description, pages):
        body = "\n".join(f"=== PAGE {n} ===\n{t}" for n, t in pages.items())
        msg = self.client.messages.create(
            model=self.model, max_tokens=400,
            messages=[{"role": "user", "content": PROMPT.format(field=field, description=description, pages=body)}])
        txt = msg.content[0].text.strip()
        try:
            r = json.loads(txt[txt.index("{"): txt.rindex("}") + 1])
        except ValueError:
            return None
        return r if r.get("value") is not None else None
