from __future__ import annotations

import re
from typing import TYPE_CHECKING

from llmgate.rules.base import Rule, RuleResult

if TYPE_CHECKING:
    from llmgate.core.context import RequestContext


class KeywordRejectRule(Rule):
    def __init__(self, config: dict) -> None:
        super().__init__(config)
        self._keywords: list[str] = self._config.get("keywords", [])
        self._patterns: list[dict] = self._config.get("patterns", [])
        self._case_sensitive: bool = self._config.get("case_sensitive", False)
        self._skip_if_system_contains: list[str] = self._config.get(
            "skip_if_system_contains", []
        )
        self._error_message: str = self._config.get(
            "error_message", "Request rejected: banned keyword policy violation."
        )
        self._alert_collectors: list[str] = self._config.get("alert_collectors", [])
        flags = 0 if self._case_sensitive else re.IGNORECASE
        self._compiled = [
            (p["name"], re.compile(p["regex"], flags))
            for p in self._patterns
        ]

    async def evaluate(self, context: "RequestContext") -> RuleResult:
        system_text = context.analysis.system_text
        for skip_phrase in self._skip_if_system_contains:
            if skip_phrase in system_text:
                return self._not_triggered()

        text = context.analysis.user_text

        # plain keyword matching
        compare = text if self._case_sensitive else text.lower()
        for keyword in self._keywords:
            kw = keyword if self._case_sensitive else keyword.lower()
            if kw in compare:
                return RuleResult(
                    triggered=True,
                    kind=self.kind,
                    rule_id=self.rule_id,
                    message=self._error_message,
                    metadata={"matched": keyword, "match_type": "keyword", "alert_collectors": self._alert_collectors},
                )

        # regex pattern matching
        for name, pattern in self._compiled:
            match = pattern.search(text)
            if match:
                return RuleResult(
                    triggered=True,
                    kind=self.kind,
                    rule_id=self.rule_id,
                    message=self._error_message,
                    metadata={"matched": name, "match_type": "pattern", "value": match.group(), "alert_collectors": self._alert_collectors},
                )

        return self._not_triggered()
