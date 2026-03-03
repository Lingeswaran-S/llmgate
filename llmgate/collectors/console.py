from __future__ import annotations

import json
from datetime import datetime
from typing import TYPE_CHECKING, Any

from llmgate.collectors.base import Collector

if TYPE_CHECKING:
    from llmgate.core.session import SessionData
    from llmgate.rules.base import RuleResult


class ConsoleCollector(Collector):
    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._format = config.get("format", "pretty")

    async def collect(
        self,
        session: "SessionData",
        triggered_rules: list["RuleResult"],
        raw_payload: dict[str, Any],
    ) -> None:
        try:
            if self._format == "json":
                print(json.dumps(self._to_dict(session, triggered_rules)))
            else:
                self._pretty(session, triggered_rules)
        except Exception:
            pass

    def _to_dict(self, session: "SessionData", triggered_rules: list["RuleResult"]) -> dict:
        return {
            "timestamp": datetime.utcnow().isoformat(),
            "session_id": f"...{session.session_id[-12:]}",
            "model": session.model,
            "tier": session.tier,
            "last_cost_usd": round(session.last_cost_usd, 6),
            "cumulative_cost_usd": round(session.cumulative_cost_usd, 6),
            "total_requests": session.total_requests,
            "triggered_rules": [r.rule_id for r in triggered_rules if r.triggered],
        }

    def _pretty(self, session: "SessionData", triggered_rules: list["RuleResult"]) -> None:
        fired = [r for r in triggered_rules if r.triggered]
        print("─" * 60)
        print(f"[SESSION] ...{session.session_id[-12:]}")
        print(f"  Model  : {session.model} ({session.tier})")
        print(f"  Tokens : in={session.last_input_tokens}  out={session.last_output_tokens}  cache={session.last_cache_read_tokens}")
        print(f"  Cost   : ${session.last_cost_usd:.6f}  (session total: ${session.cumulative_cost_usd:.6f}, {session.total_requests} reqs)")
        if fired:
            print(f"  Rules  : {', '.join(r.rule_id for r in fired)}")
        print("─" * 60)
