"""Model access, over any OpenAI-compatible endpoint.

Default target is NEAR AI (https://cloud-api.near.ai/v1). Swap the three
SLUICE_* values in .env for any other provider; nothing else changes.
"""
from __future__ import annotations

import json

import certifi
import requests


class LLM:
    def __init__(self, cfg):
        self.cfg = cfg
        self.tokens_in = 0
        self.tokens_out = 0

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        payload = {"model": self.cfg.model, "messages": messages, "temperature": 0}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        r = requests.post(
            f"{self.cfg.api_base.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.cfg.api_key}",
                "Content-Type": "application/json",
            },
            data=json.dumps(payload),
            verify=certifi.where(),
            timeout=120,
        )
        if r.status_code != 200:
            raise RuntimeError(f"model error {r.status_code}: {r.text[:300]}")
        data = r.json()
        usage = data.get("usage") or {}
        self.tokens_in += usage.get("prompt_tokens", 0)
        self.tokens_out += usage.get("completion_tokens", 0)
        msg = data["choices"][0]["message"]
        return {
            "content": msg.get("content") or "",
            "tool_calls": msg.get("tool_calls") or [],
            "usage": usage,
        }

    @property
    def cost_usd(self) -> float:
        # rough, for the dashboard only; counts tokens as if at a cheap tier
        return round((self.tokens_in * 0.14 + self.tokens_out * 0.28) / 1_000_000, 6)
