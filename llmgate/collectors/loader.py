from __future__ import annotations

import logging
from typing import Type

from llmgate.collectors.base import Collector
from llmgate.collectors.console import ConsoleCollector
from llmgate.collectors.file import FileCollector
from llmgate.collectors.mongo import MongoCollector
from llmgate.collectors.slack import SlackCollector
from llmgate.collectors.webhook import WebhookCollector
from llmgate.core.config import CollectorConfig

logger = logging.getLogger(__name__)

_REGISTRY: dict[str, Type[Collector]] = {
    "console": ConsoleCollector,
    "file": FileCollector,
    "webhook": WebhookCollector,
    "slack": SlackCollector,
    "mongo": MongoCollector,
}


def load_collectors(collector_configs: list[CollectorConfig]) -> dict[str, Collector]:
    collectors: dict[str, Collector] = {}
    for cfg in collector_configs:
        cls = _REGISTRY.get(cfg.type)
        if cls is None:
            logger.warning(f"Unknown collector type {cfg.type!r} for id={cfg.id!r}")
            continue
        merged = {"mode": cfg.mode, **cfg.config}
        collectors[cfg.id] = cls(merged)
        logger.info(f"Loaded collector {cfg.id!r} ({cfg.type})")
    return collectors
