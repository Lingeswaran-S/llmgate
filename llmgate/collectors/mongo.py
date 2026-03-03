from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from llmgate.collectors.base import Collector

if TYPE_CHECKING:
    from llmgate.core.session import SessionData
    from llmgate.rules.base import RuleResult

logger = logging.getLogger(__name__)


class MongoCollector(Collector):
    """
    Stores user prompts in MongoDB, one document per session.

    Document shape (keyed by session_id):
    {
      "_id":                  "<session_id>",
      "session_id":           "<session_id>",
      "model":                "claude-haiku-4-5-...",
      "tier":                 "haiku",
      "first_seen":           <datetime>,
      "last_seen":            <datetime>,
      "total_requests":       6,
      "cumulative_cost_usd":  0.049948,
      "prompts": [
        {
          "timestamp":       <datetime>,
          "user_prompt":     "what is 2 + 2?",
          "input_tokens":    350,
          "output_tokens":   586,
          "cache_tokens":    37966,
          "cost_usd":        0.007077,
          "duration_ms":     3241.5,
          "triggered_rules": ["pii-warn-001"]
        },
        ...
      ]
    }

    Each request appends one entry to the `prompts` array and updates
    the session-level totals via a single atomic findOneAndUpdate.
    """

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        uri = os.path.expandvars(config.get("uri", "mongodb://localhost:27017"))
        db_name = config.get("database", "llmgate")
        collection_name = config.get("collection", "sessions")

        try:
            import motor.motor_asyncio as motor  # type: ignore
            client = motor.AsyncIOMotorClient(uri)
            self._collection = client[db_name][collection_name]
            logger.info(
                f"MongoCollector connected — {uri} / {db_name}.{collection_name}"
            )
        except ImportError:
            logger.error(
                "motor is not installed. Run: pip install 'llmgate[mongo]'"
            )
            self._collection = None

    async def collect(
        self,
        session: "SessionData",
        triggered_rules: list["RuleResult"],
        raw_payload: dict[str, Any],
    ) -> None:
        if self._collection is None:
            return

        user_prompt = ""
        for r in triggered_rules:
            if "user_text_preview" in r.metadata:
                user_prompt = r.metadata["user_text_preview"]
                break

        fired_ids = [r.rule_id for r in triggered_rules if r.triggered]

        prompt_entry = {
            "timestamp":       datetime.now(timezone.utc),
            "user_prompt":     user_prompt,
            "input_tokens":    session.last_input_tokens,
            "output_tokens":   session.last_output_tokens,
            "cache_tokens":    session.last_cache_read_tokens,
            "cost_usd":        session.last_cost_usd,
            "duration_ms":     session.last_duration_ms,
            "triggered_rules": fired_ids,
        }

        try:
            await self._collection.find_one_and_update(
                {"_id": session.session_id},
                {
                    "$set": {
                        "session_id":          session.session_id,
                        "model":               session.model,
                        "tier":                session.tier,
                        "last_seen":           datetime.now(timezone.utc),
                        "total_requests":      session.total_requests,
                        "cumulative_cost_usd": session.cumulative_cost_usd,
                    },
                    "$setOnInsert": {
                        "first_seen": datetime.now(timezone.utc),
                    },
                    "$push": {
                        "prompts": prompt_entry,
                    },
                },
                upsert=True,
            )
        except Exception as exc:
            logger.error(f"MongoCollector write failed: {exc}")
