from abc import ABC, abstractmethod
from llmgate.core.context import RequestContext


class Analyzer(ABC):
    """Enriches a RequestContext with derived data before rules run. Never blocks a request."""

    @abstractmethod
    async def analyze(self, context: RequestContext) -> None:
        """Populate context.analysis fields in-place."""
