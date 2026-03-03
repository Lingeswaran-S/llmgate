from __future__ import annotations

import os
from datetime import datetime
from typing import TYPE_CHECKING, Any

import httpx

from llmgate.collectors.base import Collector

if TYPE_CHECKING:
    from llmgate.core.session import SessionData
    from llmgate.rules.base import RuleResult


class SlackCollector(Collector):
    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._url = os.path.expandvars(config.get("url", ""))
        self._timeout = config.get("timeout_seconds", 5)
        self._channel = config.get("channel", "")

    async def collect(
        self,
        session: "SessionData",
        triggered_rules: list["RuleResult"],
        raw_payload: dict[str, Any],
    ) -> None:
        if not self._url:
            return

        fired = [r for r in triggered_rules if r.triggered]
        if not fired:
            return

        lines = [f"*llmgate alert* — `...{session.session_id[-12:]}`"]
        for r in fired:
            icon = "🚫" if r.kind == "reject" else "⚠️"
            lines.append(f"{icon} `{r.rule_id}`: {r.message}")
        lines.append(
            f"_Model: {session.model} | Cost: ${session.last_cost_usd:.6f} | "
            f"Session total: ${session.cumulative_cost_usd:.6f} ({session.total_requests} reqs)_"
        )

        body: dict[str, Any] = {"text": "\n".join(lines)}
        if self._channel:
            body["channel"] = self._channel

        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                await client.post(self._url, json=body)
        except Exception:
            pass
