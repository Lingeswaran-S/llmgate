from __future__ import annotations

import json
import logging
from pathlib import Path

from llmgate.rules.base import Rule
from llmgate.rules.registry import REGISTRY

logger = logging.getLogger(__name__)


def load_rules(rules_dir: str) -> list[Rule]:
    path = Path(rules_dir)
    if not path.exists():
        logger.warning(f"Rules directory not found: {path.resolve()}")
        return []

    rules: list[Rule] = []
    for json_file in sorted(path.rglob("*.json")):
        try:
            config = json.loads(json_file.read_text(encoding="utf-8"))
            if not config.get("enabled", True):
                continue
            rule_type = config.get("type")
            cls = REGISTRY.get(rule_type)
            if cls is None:
                logger.warning(
                    f"Unknown rule type {rule_type!r} in {json_file}. "
                    f"Available: {list(REGISTRY)}"
                )
                continue
            rules.append(cls(config))
            logger.info(f"Loaded rule {config['id']} ({rule_type}) from {json_file.name}")
        except Exception as exc:
            logger.error(f"Failed to load rule from {json_file}: {exc}")

    return rules
