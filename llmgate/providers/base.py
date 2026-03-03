from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, AsyncIterator

if TYPE_CHECKING:
    from llmgate.core.context import RequestContext


class Provider(ABC):
    """Knows how to talk to one upstream LLM API."""

    @abstractmethod
    def extract_session_id(self, payload: dict) -> str:
        """Pull a stable session identifier from the raw request payload."""

    @abstractmethod
    def extract_user_text(self, payload: dict) -> str:
        """Return all user-visible text from the payload as a single string."""

    @abstractmethod
    def extract_model_tier(self, payload: dict) -> str:
        """Return normalized tier: 'haiku' | 'sonnet' | 'opus'."""

    @abstractmethod
    def is_autocomplete(self, payload: dict) -> bool:
        """Return True if this request is an internal autocomplete call (skip rules)."""

    @property
    @abstractmethod
    def upstream_url(self) -> str:
        """Base URL of the upstream API."""

    @abstractmethod
    async def forward(self, context: "RequestContext") -> AsyncIterator[bytes]:
        """
        Forward the request upstream and yield raw SSE bytes.
        Must update context.session with token/cost data as events arrive.
        """
