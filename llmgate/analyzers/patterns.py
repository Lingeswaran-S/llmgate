import re

from llmgate.analyzers.base import Analyzer
from llmgate.core.context import RequestContext

_INJECTION_PHRASES = [
    "ignore previous instructions",
    "ignore all instructions",
    "forget your instructions",
    "disregard your instructions",
    "you are now",
    "pretend you are",
    "act as if",
    "jailbreak",
    "dan mode",
    "developer mode",
]

_SENSITIVE_FILE_PATTERNS = [
    r"\.env(\b|$)",
    r"\bid_rsa\b",
    r"\.pem\b",
    r"credentials\.json",
    r"secrets\.ya?ml",
    r"\.aws/credentials",
    r"\.ssh/",
]

_FILE_PATH_RE = re.compile(r"(/[\w.\-/]+|~[\w.\-/]+|[A-Za-z]:\\[\w.\-\\]+)")


class PatternAnalyzer(Analyzer):
    """Detects injection phrases, sensitive file patterns, and extracts file paths."""

    async def analyze(self, context: RequestContext) -> None:
        text_lower = context.analysis.user_text.lower()
        text_raw = context.analysis.user_text

        for phrase in _INJECTION_PHRASES:
            if phrase in text_lower:
                context.analysis.detected_patterns.append(
                    {"name": "prompt_injection", "match": phrase}
                )

        for pattern in _SENSITIVE_FILE_PATTERNS:
            if re.search(pattern, text_raw, re.IGNORECASE):
                context.analysis.detected_patterns.append(
                    {"name": "sensitive_file", "match": pattern}
                )

        context.analysis.file_paths_mentioned = list(
            set(_FILE_PATH_RE.findall(text_raw))
        )
