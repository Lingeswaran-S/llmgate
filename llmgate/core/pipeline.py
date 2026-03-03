from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Any

from fastapi import Request
from fastapi.responses import JSONResponse, StreamingResponse

from llmgate.core.context import AnalysisResult, RequestContext
from llmgate.core.session import get_session_store
from llmgate.rules.base import RuleKind

if TYPE_CHECKING:
    from llmgate.analyzers.base import Analyzer
    from llmgate.collectors.base import Collector
    from llmgate.providers.base import Provider
    from llmgate.rules.base import Rule, RuleResult
    from llmgate.rules.engine import RuleEngine

logger = logging.getLogger(__name__)


async def _dispatch(collector: "Collector", coro) -> None:
    """Run a collector coroutine according to its mode."""
    if collector.mode == "sync":
        await coro
    else:
        asyncio.create_task(coro)


class Pipeline:
    def __init__(
        self,
        provider: "Provider",
        analyzers: list["Analyzer"],
        rule_engine: "RuleEngine",
        collectors: dict[str, "Collector"],
    ) -> None:
        self._provider = provider
        self._analyzers = analyzers
        self._rule_engine = rule_engine
        self._collectors = collectors

    async def handle(self, request: Request) -> Any:
        payload = await request.json()
        raw_headers = dict(request.headers)

        provider = self._provider
        store = get_session_store()

        session_id = provider.extract_session_id(payload)
        model = payload.get("model", "unknown")
        tier = provider.extract_model_tier(payload)
        provider_name = type(provider).__name__

        session = await store.get_or_create(session_id, provider_name, model, tier)

        context = RequestContext(
            raw_payload=payload,
            raw_headers=raw_headers,
            provider_name=provider_name,
            session=session,
            request_start_ms=time.time() * 1000,
        )

        is_autocomplete = provider.is_autocomplete(payload)
        warn_results: list[RuleResult] = []
        collect_rules: list[Rule] = []

        if not is_autocomplete:
            for analyzer in self._analyzers:
                try:
                    await analyzer.analyze(context)
                except Exception as exc:
                    logger.error(f"Analyzer {type(analyzer).__name__} error: {exc}")

            reject_result, warn_results, collect_rules = (
                await self._rule_engine.evaluate_preflight(context)
            )

            if reject_result:
                for cid in reject_result.metadata.get("alert_collectors", []):
                    collector = self._collectors.get(cid)
                    if collector:
                        await _dispatch(collector, collector.alert(session, reject_result))
                return JSONResponse(
                    status_code=400,
                    content={
                        "type": "error",
                        "error": {
                            "type": "invalid_request_error",
                            "message": reject_result.message,
                        },
                    },
                )

            for warn in warn_results:
                alert_ids: list[str] = warn.metadata.get("alert_collectors", [])
                for cid in alert_ids:
                    collector = self._collectors.get(cid)
                    if collector:
                        await _dispatch(collector, collector.alert(session, warn))

        async def _stream():
            try:
                async for chunk in provider.forward(context):
                    yield chunk
            finally:
                context.request_end_ms = time.time() * 1000
                context.session.last_duration_ms = (
                    context.request_end_ms - context.request_start_ms
                )
                context.session.total_requests += 1
                context.session.total_input_tokens += context.session.last_input_tokens
                context.session.total_cache_read_tokens += context.session.last_cache_read_tokens
                context.session.total_output_tokens += context.session.last_output_tokens
                context.session.cumulative_cost_usd += context.session.last_cost_usd
                await store.update(context.session)

                all_triggered = list(warn_results)
                for rule in collect_rules:
                    try:
                        post_result = await rule.post_evaluate(context)
                        if post_result.triggered:
                            all_triggered.append(post_result)
                            collector_ids: list[str] = post_result.metadata.get(
                                "collector_ids", []
                            )
                            for cid in collector_ids:
                                collector = self._collectors.get(cid)
                                if collector:
                                    await _dispatch(
                                        collector,
                                        collector.collect(session, all_triggered, payload),
                                    )
                    except Exception as exc:
                        logger.error(f"Post-flight rule {rule.rule_id} error: {exc}")

        return StreamingResponse(
            _stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
