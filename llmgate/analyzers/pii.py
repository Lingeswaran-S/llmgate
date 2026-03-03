import re

from llmgate.analyzers.base import Analyzer
from llmgate.core.context import RequestContext

_PATTERNS = [
    {"name": "email", "regex": r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}"},
    {"name": "aws_access_key", "regex": r"AKIA[0-9A-Z]{16}"},
    {"name": "private_key", "regex": r"-----BEGIN (RSA|EC|OPENSSH) PRIVATE KEY-----"},
    {"name": "connection_string", "regex": r"(mongodb|postgresql|mysql)://[^\s]+"},
    {"name": "github_token", "regex": r"gh[ps]_[A-Za-z0-9]{36}"},
    {
        "name": "generic_secret",
        "regex": r"(?i)(api[_\-]?key|secret[_\-]?key|password)\s*[=:]\s*['\"]?[A-Za-z0-9_\-\.]{8,}",
    },
]


class PIIAnalyzer(Analyzer):
    """Regex-based PII scanner — populates context.analysis.detected_pii."""

    async def analyze(self, context: RequestContext) -> None:
        full_text = context.analysis.user_text
        for pattern in _PATTERNS:
            for match in re.findall(pattern["regex"], full_text):
                value = match if isinstance(match, str) else match[0]
                context.analysis.detected_pii.append(
                    {"name": pattern["name"], "match": value}
                )
