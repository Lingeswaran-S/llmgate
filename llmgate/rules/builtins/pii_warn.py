from __future__ import annotations

from typing import TYPE_CHECKING

from llmgate.rules.base import Rule, RuleResult

if TYPE_CHECKING:
    from llmgate.core.context import RequestContext


class PIIWarnRule(Rule):
    def __init__(self, config: dict) -> None:
        super().__init__(config)
        self._alert_collectors: list[str] = self._config.get("alert_collectors", [])
        self._extra_patterns: list[dict] = self._config.get("patterns", [])

    async def evaluate(self, context: "RequestContext") -> RuleResult:
        import re

        detected = list(context.analysis.detected_pii)

        # run any additional patterns defined in the rule JSON
        for pattern in self._extra_patterns:
            for match in re.findall(pattern["regex"], context.analysis.user_text):
                value = match if isinstance(match, str) else match[0]
                if not any(d["name"] == pattern["name"] and d["match"] == value for d in detected):
                    detected.append({"name": pattern["name"], "match": value})

        if not detected:
            return self._not_triggered()
        names = list({p["name"] for p in detected})
        return RuleResult(
            triggered=True,
            kind=self.kind,
            rule_id=self.rule_id,
            message=f"PII detected: {', '.join(names)}",
            metadata={"pii_types": names, "alert_collectors": self._alert_collectors},
        )
