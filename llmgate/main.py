from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from llmgate.analyzers.content import ContentAnalyzer
from llmgate.analyzers.patterns import PatternAnalyzer
from llmgate.analyzers.pii import PIIAnalyzer
from llmgate.collectors.loader import load_collectors
from llmgate.core.config import get_settings
from llmgate.core.pipeline import Pipeline
from llmgate.core.session import init_session_store
from llmgate.providers.anthropic import AnthropicProvider
from llmgate.routes import health, messages
from llmgate.rules.engine import RuleEngine
from llmgate.rules.loader import load_rules

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(name)s  %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()

    ss_cfg = settings.session_store
    db_path = ss_cfg.path if ss_cfg.backend == "sqlite" else None
    store = init_session_store(db_path=db_path)
    await store.init()

    provider = AnthropicProvider()
    analyzers = [
        ContentAnalyzer(provider),
        PIIAnalyzer(),
        PatternAnalyzer(),
    ]
    rules = load_rules(settings.rules.directory)
    rule_engine = RuleEngine(rules)
    collectors = load_collectors(settings.collectors)

    app.state.pipeline = Pipeline(provider, analyzers, rule_engine, collectors)

    logger.info(
        f"llmgate started — provider={settings.provider.name} "
        f"rules={len(rules)} collectors={list(collectors)}"
    )
    yield
    logger.info("llmgate shutting down")


def create_app() -> FastAPI:
    app = FastAPI(title="llmgate", version="0.1.0", lifespan=lifespan)
    app.include_router(messages.router)
    app.include_router(health.router)
    return app


app = create_app()
