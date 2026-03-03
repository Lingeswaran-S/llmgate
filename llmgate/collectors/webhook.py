from __future__ import annotations

import os
from datetime import datetime
from typing import TYPE_CHECKING, Any

import httpx

from llmgate.collectors.base import Collector

if TYPE_CHECKING:
    from llmgate.core.session import SessionData
    from llmgate.rules.base import RuleResult


class WebhookCollector(Collector):
    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._url = os.path.expandvars(config.get("url", ""))
        self._timeout = config.get("timeout_seconds", 5)
        self._headers = {
            k: os.path.expandvars(v)
            for k, v in config.get("headers", {}).items()
        }

    async def collect(
        self,
        session: "SessionData",
        triggered_rules: list["RuleResult"],
        raw_payload: dict[str, Any],
    ) -> None:
        if not self._url:
            return

        user_text_preview = ""
        for r in triggered_rules:
            if "user_text_preview" in r.metadata:
                user_text_preview = r.metadata["user_text_preview"]
                break

        payload = {
            "timestamp": datetime.utcnow().isoformat(),
            "session_id": session.session_id,
            "model": session.model,
            "tier": session.tier,
            "last_cost_usd": session.last_cost_usd,
            "cumulative_cost_usd": session.cumulative_cost_usd,
            "total_requests": session.total_requests,
            "user_prompt": user_text_preview,
            "triggered_rules": [
                {"id": r.rule_id, "kind": r.kind, "message": r.message}
                for r in triggered_rules
                if r.triggered
            ],
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                await client.post(self._url, json=payload, headers=self._headers)
        except Exception:
            pass
