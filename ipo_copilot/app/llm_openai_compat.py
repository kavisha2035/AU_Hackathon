"""Minimal OpenAI-compatible chat client with the same call shape the Anthropic classes use
(`client.messages.create(model, max_tokens, [system], messages) -> .content[0].text`). Standard library only."""
from __future__ import annotations
import json
import urllib.request
from types import SimpleNamespace


class OpenAICompatClient:
    def __init__(self, api_key: str, base_url: str, timeout: float = 60):
        self.api_key, self.base_url, self.timeout = api_key, base_url.rstrip("/"), timeout
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, model, max_tokens, messages, system=None):
        msgs = ([{"role": "system", "content": system}] if system else []) + list(messages)
        req = urllib.request.Request(self.base_url + "/chat/completions", method="POST",
                                     data=json.dumps({"model": model, "max_tokens": max_tokens, "messages": msgs}).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.api_key})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            body = json.loads(r.read().decode("utf-8"))
        return SimpleNamespace(content=[SimpleNamespace(text=body["choices"][0]["message"]["content"] or "")])
