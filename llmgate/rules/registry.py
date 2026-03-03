from typing import Type

from llmgate.rules.base import Rule
from llmgate.rules.builtins.cost_budget import CostBudgetRule
from llmgate.rules.builtins.keyword_reject import KeywordRejectRule
from llmgate.rules.builtins.pii_warn import PIIWarnRule
from llmgate.rules.builtins.prompt_injection import PromptInjectionRule
from llmgate.rules.builtins.rate_limit import RateLimitRule
from llmgate.rules.builtins.sensitive_file import SensitiveFileWarnRule
from llmgate.rules.builtins.session_collect import SessionCollectRule

REGISTRY: dict[str, Type[Rule]] = {
    "keyword_reject": KeywordRejectRule,
    "keyword_warn": KeywordRejectRule,   # same logic, kind="warn" in JSON controls behaviour
    "pii_warn": PIIWarnRule,
    "cost_budget": CostBudgetRule,
    "rate_limit": RateLimitRule,
    "prompt_injection": PromptInjectionRule,
    "sensitive_file": SensitiveFileWarnRule,
    "session_collect": SessionCollectRule,
}
