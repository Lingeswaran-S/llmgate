from __future__ import annotations

from typing import TYPE_CHECKING

from llmgate.rules.base import Rule, RuleKind, RuleResult

if TYPE_CHECKING:
    from llmgate.core.context import RequestContext


class SessionCollectRule(Rule):
    """
    Collect rule that fires after every completed request.
    Pre-flight evaluate() marks it as triggered so the pipeline knows to call post_evaluate().
    post_evaluate() runs after the stream completes when token counts are final.
    """

    def __init__(self, config: dict) -> None:
        super().__init__(config)
        self._collector_ids: list[str] = self._config.get("collectors", [])
        self._preview_chars: int = self._config.get("user_text_preview_chars", 200)

    async def evaluate(self, context: "RequestContext") -> RuleResult:
        # Signal to pipeline that this rule needs post_evaluate
        return RuleResult(
            triggered=True,
            kind=self.kind,
            rule_id=self.rule_id,
            message="session data collection scheduled",
            metadata={"collector_ids": self._collector_ids},
        )

    async def post_evaluate(self, context: "RequestContext") -> RuleResult:
        preview = context.analysis.last_user_input[: self._preview_chars] if self._preview_chars else ""
        return RuleResult(
            triggered=True,
            kind=self.kind,
            rule_id=self.rule_id,
            message="session data collected",
            metadata={
                "collector_ids": self._collector_ids,
                "user_text_preview": preview,
            },
        )
