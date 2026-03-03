from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from llmgate.core.session import SessionData


@dataclass
class AnalysisResult:
    user_text: str = ""           # all user text joined (used for PII/pattern analysis)
    last_user_input: str = ""     # only what the user actually typed in the last turn
    system_text: str = ""
    all_text_blocks: list[str] = field(default_factory=list)
    detected_pii: list[dict[str, Any]] = field(default_factory=list)
    detected_patterns: list[dict[str, Any]] = field(default_factory=list)
    file_paths_mentioned: list[str] = field(default_factory=list)


@dataclass
class RequestContext:
    raw_payload: dict[str, Any]
    raw_headers: dict[str, str]
    provider_name: str
    session: SessionData
    analysis: AnalysisResult = field(default_factory=AnalysisResult)
    request_start_ms: float = 0.0
    request_end_ms: float = 0.0
    extra: dict[str, Any] = field(default_factory=dict)
