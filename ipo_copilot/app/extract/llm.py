"""LLM interface. Only PUBLIC text is ever passed in. The LLM returns structured JSON
for one field and never does arithmetic."""
from __future__ import annotations
import json
from typing import Protocol


class LLMClient(Protocol):
    def extract(self, field: str, description: str, pages: dict[int, str]) -> dict | None:
        """Return {"value": str|number, "page": int, "excerpt": str} or None if not found."""
    # Optional: extract_batch(items: list[tuple[str, str]], pages) -> dict[field, result|None]
    # One call per RHP section instead of one per field. The extractor uses it when present.


PROMPT = """You extract one value from public IPO offer-document pages.
Field: {field} ({description}).
Return ONLY JSON: {{"value": <as printed>, "page": <page number>, "excerpt": <exact short quote>}}
or {{"value": null}} if absent. Do not calculate, infer, or round. Copy the value as printed.

{pages}"""


BATCH_PROMPT = """You extract values from public IPO offer-document pages.
Fields:
{fields}
Return ONLY a JSON object mapping each field name to {{"value": <as printed>, "page": <page number>, "excerpt": <exact short quote>}}
or to {{"value": null}} when absent. Do not calculate, infer, or round. Copy values as printed. Use each field's own value, never another field's.

{pages}"""


def _json_obj(txt: str):
    try:
        return json.loads(txt[txt.index("{"): txt.rindex("}") + 1])
    except ValueError:
        return None


class AnthropicLLM:
    """Real client. Point base_url at a private/no-retention endpoint in production."""
    def __init__(self, model: str = "claude-sonnet-5-5", client=None, **client_kwargs):
        if client is None:
            import anthropic
            client = anthropic.Anthropic(**client_kwargs)
        self.client = client; self.model = model

    def extract(self, field, description, pages):
        body = "\n".join(f"=== PAGE {n} ===\n{t}" for n, t in pages.items())
        msg = self.client.messages.create(
            model=self.model, max_tokens=400,
            messages=[{"role": "user", "content": PROMPT.format(field=field, description=description, pages=body)}])
        r = _json_obj(msg.content[0].text.strip())
        return r if r and r.get("value") is not None else None

    def extract_batch(self, items, pages):
        """items: [(field, description)]. Returns {field: result|None}; {} if the reply was unreadable."""
        body = "\n".join(f"=== PAGE {n} ===\n{t}" for n, t in pages.items())
        fields = "\n".join(f"- {f} ({d})" for f, d in items)
        msg = self.client.messages.create(
            model=self.model, max_tokens=200 + 250 * len(items),
            messages=[{"role": "user", "content": BATCH_PROMPT.format(fields=fields, pages=body)}])
        obj = _json_obj(msg.content[0].text.strip())
        if not isinstance(obj, dict):
            return {}
        return {f: (r if isinstance(r, dict) and r.get("value") is not None else None)
                for f, r in obj.items() if f in {n for n, _ in items}}
