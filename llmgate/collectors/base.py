from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from llmgate.core.session import SessionData
    from llmgate.rules.base import RuleResult


class Collector(ABC):
    """
    Receives session data and rule results after each request.

    mode="async"  (default) — fire-and-forget via asyncio.create_task().
                              Response is returned to the client immediately;
                              the collect() call runs in the background.
    mode="sync"             — awaited in the post-flight step.
                              Pipeline waits for collect() to finish before
                              closing the request. Use for critical writes
                              (e.g. MongoDB audit, compliance logging) where
                              you must confirm the write succeeded.
    """

    def __init__(self, config: dict[str, Any]) -> None:
        self._config = config
        self.mode: str = config.get("mode", "async")   # "async" | "sync"

    @abstractmethod
    async def collect(
        self,
        session: "SessionData",
        triggered_rules: list["RuleResult"],
        raw_payload: dict[str, Any],
    ) -> None:
        """Dispatch data to the external system. Must not raise."""

    async def alert(self, session: "SessionData", rule: "RuleResult") -> None:
        """Called for real-time WARN notifications. Defaults to collect()."""
        await self.collect(session, [rule], {})
