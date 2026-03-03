from __future__ import annotations

from typing import TYPE_CHECKING

from llmgate.rules.base import Rule, RuleResult

if TYPE_CHECKING:
    from llmgate.core.context import RequestContext


class CostBudgetRule(Rule):
    def __init__(self, config: dict) -> None:
        super().__init__(config)
        self._max_cost: float = self._config.get("max_session_cost_usd", 10.0)
        self._error_message: str = self._config.get(
            "error_message", "Session budget exceeded. Contact your administrator."
        )

    async def evaluate(self, context: "RequestContext") -> RuleResult:
        if context.session.cumulative_cost_usd >= self._max_cost:
            return RuleResult(
                triggered=True,
                kind=self.kind,
                rule_id=self.rule_id,
                message=self._error_message,
                metadata={
                    "cumulative_cost_usd": context.session.cumulative_cost_usd,
                    "max_cost_usd": self._max_cost,
                },
            )
        return self._not_triggered()
