from __future__ import annotations

import json
from typing import AsyncIterator

import httpx

from llmgate.core.config import get_settings
from llmgate.core.context import RequestContext
from llmgate.providers.base import Provider


class AnthropicProvider(Provider):
    def __init__(self) -> None:
        cfg = get_settings()
        self._upstream = cfg.provider.upstream_url
        self._pricing = cfg.pricing

    def extract_session_id(self, payload: dict) -> str:
        try:
            raw = payload.get("metadata", {}).get("user_id", "{}")
            meta = json.loads(raw)
            return meta.get("session_id", "default")
        except Exception:
            return "default"

    def extract_user_text(self, payload: dict) -> str:
        messages = payload.get("messages", [])
        parts: list[str] = []
        for msg in messages:
            if msg.get("role") != "user":
                continue
            content = msg.get("content", "")
            if isinstance(content, str):
                parts.append(content)
            elif isinstance(content, list):
                for block in content:
                    if block.get("type") == "text":
                        parts.append(block.get("text", ""))
        return "\n".join(parts)

    def extract_last_user_input(self, payload: dict) -> str:
        """Return only what the user actually typed — the last non-system-reminder
        text block from the last user message in the conversation."""
        messages = payload.get("messages", [])
        last_user = next(
            (m for m in reversed(messages) if m.get("role") == "user"), None
        )
        if last_user is None:
            return ""
        content = last_user.get("content", "")
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, list):
            # walk blocks in reverse, skip system-reminders and tool results
            for block in reversed(content):
                if block.get("type") != "text":
                    continue
                text = block.get("text", "").strip()
                if text and not text.startswith("<system-reminder>"):
                    return text
        return ""

    def extract_system_text(self, payload: dict) -> str:
        system = payload.get("system", "")
        if isinstance(system, str):
            return system
        if isinstance(system, list):
            return "\n".join(
                b.get("text", "") for b in system if b.get("type") == "text"
            )
        return ""

    def extract_model_tier(self, payload: dict) -> str:
        model = payload.get("model", "").lower()
        if "haiku" in model:
            return "haiku"
        if "opus" in model:
            return "opus"
        return "sonnet"

    def is_autocomplete(self, payload: dict) -> bool:
        return "[SUGGESTION MODE" in self.extract_system_text(payload)

    @property
    def upstream_url(self) -> str:
        return self._upstream

    async def forward(self, context: RequestContext) -> AsyncIterator[bytes]:
        headers = {
            k: v
            for k, v in context.raw_headers.items()
            if k.lower() not in ("host", "content-length")
        }

        tier = context.session.tier
        pricing = getattr(self._pricing, tier, self._pricing.haiku)

        input_tokens = 0
        cache_read_tokens = 0
        output_tokens = 0

        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream(
                "POST",
                f"{self._upstream}/v1/messages",
                headers=headers,
                json=context.raw_payload,
            ) as response:
                async for line in response.aiter_lines():
                    if line.startswith("data: "):
                        try:
                            data = json.loads(line[6:])
                            event_type = data.get("type")
                            if event_type == "message_start":
                                usage = data.get("message", {}).get("usage", {})
                                input_tokens = usage.get("input_tokens", 0)
                                cache_read_tokens = usage.get("cache_read_input_tokens", 0)
                            elif event_type == "message_delta":
                                usage = data.get("usage", {})
                                output_tokens = usage.get("output_tokens", 0)
                                cost = (
                                    input_tokens * pricing.input / 1_000_000
                                    + cache_read_tokens * pricing.cache_hit / 1_000_000
                                    + output_tokens * pricing.output / 1_000_000
                                )
                                context.session.last_input_tokens = input_tokens
                                context.session.last_cache_read_tokens = cache_read_tokens
                                context.session.last_output_tokens = output_tokens
                                context.session.last_cost_usd = cost
                        except Exception:
                            pass
                    # reconstruct SSE: aiter_lines strips \n, add it back
                    yield (line + "\n").encode()
