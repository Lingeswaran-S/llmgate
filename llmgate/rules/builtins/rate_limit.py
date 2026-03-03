from __future__ import annotations

import time
from typing import TYPE_CHECKING

from llmgate.rules.base import Rule, RuleResult

if TYPE_CHECKING:
    from llmgate.core.context import RequestContext


class RateLimitRule(Rule):
    def __init__(self, config: dict) -> None:
        super().__init__(config)
        self._max_requests: int = self._config.get("max_requests", 60)
        self._window_seconds: int = self._config.get("window_seconds", 60)
        self._error_message: str = self._config.get(
            "error_message", "Rate limit exceeded. Please slow down."
        )

    async def evaluate(self, context: "RequestContext") -> RuleResult:
        now = time.time()
        cutoff = now - self._window_seconds

        # Timestamps live in SessionData — persisted to SQLite, survive restarts.
        timestamps = context.session.rate_limit_timestamps
        timestamps[:] = [t for t in timestamps if t > cutoff]

        if len(timestamps) >= self._max_requests:
            return RuleResult(
                triggered=True,
                kind=self.kind,
                rule_id=self.rule_id,
                message=self._error_message,
                metadata={
                    "requests_in_window": len(timestamps),
                    "max_requests": self._max_requests,
                    "window_seconds": self._window_seconds,
                },
            )

        timestamps.append(now)
        return self._not_triggered()
