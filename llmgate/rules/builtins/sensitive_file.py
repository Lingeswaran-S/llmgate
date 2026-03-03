from __future__ import annotations

from typing import TYPE_CHECKING

from llmgate.rules.base import Rule, RuleResult

if TYPE_CHECKING:
    from llmgate.core.context import RequestContext


class SensitiveFileWarnRule(Rule):
    def __init__(self, config: dict) -> None:
        super().__init__(config)
        self._alert_collectors: list[str] = self._config.get("alert_collectors", [])

    async def evaluate(self, context: "RequestContext") -> RuleResult:
        matches = [
            p["match"]
            for p in context.analysis.detected_patterns
            if p["name"] == "sensitive_file"
        ]
        if not matches:
            return self._not_triggered()
        return RuleResult(
            triggered=True,
            kind=self.kind,
            rule_id=self.rule_id,
            message=f"Sensitive file pattern detected in prompt",
            metadata={
                "patterns": matches,
                "file_paths": context.analysis.file_paths_mentioned,
                "alert_collectors": self._alert_collectors,
            },
        )
