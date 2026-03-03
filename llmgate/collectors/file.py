from __future__ import annotations

import asyncio
import json
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from llmgate.collectors.base import Collector

if TYPE_CHECKING:
    from llmgate.core.session import SessionData
    from llmgate.rules.base import RuleResult


class FileCollector(Collector):
    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._path = Path(config.get("path", "./logs/audit.jsonl"))
        self._lock = asyncio.Lock()

    async def collect(
        self,
        session: "SessionData",
        triggered_rules: list["RuleResult"],
        raw_payload: dict[str, Any],
    ) -> None:
        record = {
            "timestamp": datetime.utcnow().isoformat(),
            "session_id": session.session_id,
            "provider": session.provider,
            "model": session.model,
            "tier": session.tier,
            "last_input_tokens": session.last_input_tokens,
            "last_cache_read_tokens": session.last_cache_read_tokens,
            "last_output_tokens": session.last_output_tokens,
            "last_cost_usd": session.last_cost_usd,
            "cumulative_cost_usd": session.cumulative_cost_usd,
            "total_requests": session.total_requests,
            "last_duration_ms": round(session.last_duration_ms, 1),
            "triggered_rules": [
                {"id": r.rule_id, "kind": r.kind, "message": r.message}
                for r in triggered_rules
                if r.triggered
            ],
        }
        try:
            async with self._lock:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                with open(self._path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(record) + "\n")
        except Exception:
            pass
