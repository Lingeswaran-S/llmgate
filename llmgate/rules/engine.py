from __future__ import annotations

import logging

from llmgate.core.context import RequestContext
from llmgate.rules.base import Rule, RuleKind, RuleResult

logger = logging.getLogger(__name__)


class RuleEngine:
    def __init__(self, rules: list[Rule]) -> None:
        self._rules = rules

    async def evaluate_preflight(
        self, context: RequestContext
    ) -> tuple[RuleResult | None, list[RuleResult], list[Rule]]:
        """
        Run all rules pre-flight (before upstream forward).

        Returns:
            reject_result: first REJECT that fired, or None
            warn_results:  all WARN results that fired
            collect_rules: COLLECT rules to run post-flight
        """
        reject_result: RuleResult | None = None
        warn_results: list[RuleResult] = []
        collect_rules: list[Rule] = []

        for rule in self._rules:
            if not rule.enabled:
                continue

            if rule.kind == RuleKind.COLLECT:
                collect_rules.append(rule)
                continue

            try:
                result = await rule.evaluate(context)
            except Exception as exc:
                logger.error(f"Rule {rule.rule_id} raised an error: {exc}")
                continue

            if result.triggered:
                if rule.kind == RuleKind.REJECT:
                    logger.warning(f"[REJECT] {rule.rule_id}: {result.message}")
                    return result, warn_results, collect_rules
                elif rule.kind == RuleKind.WARN:
                    logger.warning(f"[WARN] {rule.rule_id}: {result.message}")
                    warn_results.append(result)

        return reject_result, warn_results, collect_rules
