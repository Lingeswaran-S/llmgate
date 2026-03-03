from llmgate.analyzers.base import Analyzer
from llmgate.core.context import RequestContext
from llmgate.providers.anthropic import AnthropicProvider


class ContentAnalyzer(Analyzer):
    """Extracts user text, system text, and all message blocks into context.analysis."""

    def __init__(self, provider: AnthropicProvider) -> None:
        self._provider = provider

    async def analyze(self, context: RequestContext) -> None:
        payload = context.raw_payload
        context.analysis.user_text = self._provider.extract_user_text(payload)
        context.analysis.last_user_input = self._provider.extract_last_user_input(payload)
        context.analysis.system_text = self._provider.extract_system_text(payload)

        messages = payload.get("messages", [])
        for msg in messages:
            content = msg.get("content", "")
            if isinstance(content, str):
                context.analysis.all_text_blocks.append(content)
            elif isinstance(content, list):
                for block in content:
                    if block.get("type") == "text":
                        context.analysis.all_text_blocks.append(block.get("text", ""))
