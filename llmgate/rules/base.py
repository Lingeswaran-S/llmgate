from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from llmgate.core.context import RequestContext


class RuleKind(str, Enum):
    REJECT = "reject"
    WARN = "warn"
    COLLECT = "collect"


@dataclass
class RuleResult:
    triggered: bool
    kind: RuleKind
    rule_id: str
    message: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


class Rule(ABC):
    """
    One policy check. Loaded from a JSON file in rules/<kind>/.
    Must be stateless — all session state lives in RequestContext.
    """

    def __init__(self, config: dict[str, Any]) -> None:
        self.rule_id: str = config["id"]
        self.kind: RuleKind = RuleKind(config["kind"])
        self.enabled: bool = config.get("enabled", True)
        self._config: dict[str, Any] = config.get("config", {})

    @abstractmethod
    async def evaluate(self, context: "RequestContext") -> RuleResult:
        """Pre-flight check — called before forwarding upstream."""

    async def post_evaluate(self, context: "RequestContext") -> RuleResult:
        """Post-flight check — called after stream completes. Default: no-op."""
        return RuleResult(triggered=False, kind=self.kind, rule_id=self.rule_id)

    def _not_triggered(self) -> RuleResult:
        return RuleResult(triggered=False, kind=self.kind, rule_id=self.rule_id)
