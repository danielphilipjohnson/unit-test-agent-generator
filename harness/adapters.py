"""Model adapters with pinned versions (T06).

Candidates per the CTO plan: one strong closed model, one cheap closed
model, one local Ollama model. The judge is fixed and never a candidate.
API keys come from the environment; adapters raise a clear error when a
key is missing so runs fail loudly instead of silently skipping.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass

from .config import ModelSpec


class AdapterError(RuntimeError):
    pass


@dataclass
class Completion:
    text: str
    prompt_tokens: int
    completion_tokens: int
    latency_s: float
    ttft_s: float | None


class BaseAdapter:
    def __init__(self, spec: ModelSpec):
        self.spec = spec

    def complete(self, system: str, user: str, temperature: float) -> Completion:
        raise NotImplementedError

    def cost_usd(self, prompt_tokens: int, completion_tokens: int) -> float:
        return (
            prompt_tokens / 1000 * self.spec.price_per_1k_prompt_usd
            + completion_tokens / 1000 * self.spec.price_per_1k_completion_usd
        )


class AnthropicAdapter(BaseAdapter):
    def complete(self, system: str, user: str, temperature: float) -> Completion:
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise AdapterError("ANTHROPIC_API_KEY not set")
        import anthropic  # lazy: only needed when actually calling

        client = anthropic.Anthropic(api_key=key)
        start = time.monotonic()
        msg = client.messages.create(
            model=self.spec.version,
            max_tokens=8192,
            temperature=temperature,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        latency = time.monotonic() - start
        return Completion(
            text=msg.content[0].text,
            prompt_tokens=msg.usage.input_tokens,
            completion_tokens=msg.usage.output_tokens,
            latency_s=latency,
            ttft_s=None,
        )


class OpenAIAdapter(BaseAdapter):
    def complete(self, system: str, user: str, temperature: float) -> Completion:
        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            raise AdapterError("OPENAI_API_KEY not set")
        import openai

        client = openai.OpenAI(api_key=key)
        start = time.monotonic()
        resp = client.chat.completions.create(
            model=self.spec.version,
            temperature=temperature,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
        latency = time.monotonic() - start
        return Completion(
            text=resp.choices[0].message.content or "",
            prompt_tokens=resp.usage.prompt_tokens,
            completion_tokens=resp.usage.completion_tokens,
            latency_s=latency,
            ttft_s=None,
        )


class OllamaAdapter(BaseAdapter):
    """Local Ollama model; no key required, cost reported as local compute."""

    def __init__(self, spec: ModelSpec, base_url: str | None = None):
        super().__init__(spec)
        self.base_url = base_url or os.environ.get("OLLAMA_HOST", "http://localhost:11434")

    def complete(self, system: str, user: str, temperature: float) -> Completion:
        import urllib.request

        start = time.monotonic()
        payload = {
            "model": self.spec.version,
            "system": system,
            "prompt": user,
            "options": {"temperature": temperature},
            "stream": False,
        }
        req = urllib.request.Request(
            f"{self.base_url}/api/generate",
            data=__import__("json").dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        import json

        with urllib.request.urlopen(req, timeout=600) as resp:
            body = json.loads(resp.read())
        latency = time.monotonic() - start
        return Completion(
            text=body.get("response", ""),
            prompt_tokens=body.get("prompt_eval_count", 0),
            completion_tokens=body.get("eval_count", 0),
            latency_s=latency,
            ttft_s=None,
        )


def get_adapter(spec: ModelSpec) -> BaseAdapter:
    return {
        "anthropic": AnthropicAdapter,
        "openai": OpenAIAdapter,
        "ollama": OllamaAdapter,
    }[spec.provider](spec)
