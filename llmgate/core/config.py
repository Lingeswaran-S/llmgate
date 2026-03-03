from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict


class ServerConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8080
    log_level: str = "info"


class ProviderConfig(BaseModel):
    name: str = "anthropic"
    upstream_url: str = "https://api.anthropic.com"


class RulesConfig(BaseModel):
    directory: str = "./rules"


class SessionStoreConfig(BaseModel):
    backend: str = "sqlite"   # "sqlite" | "memory"
    path: str = "./data/sessions.db"


class CollectorConfig(BaseModel):
    id: str
    type: str
    mode: str = "async"
    config: dict[str, Any] = {}


class TierPricing(BaseModel):
    input: float = 0.0
    cache_hit: float = 0.0
    output: float = 0.0


class PricingConfig(BaseModel):
    haiku: TierPricing = TierPricing(input=1.0, cache_hit=0.10, output=5.0)
    sonnet: TierPricing = TierPricing(input=3.0, cache_hit=0.30, output=15.0)
    opus: TierPricing = TierPricing(input=5.0, cache_hit=0.50, output=25.0)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="LLMGATE_",
        env_nested_delimiter="__",
    )

    server: ServerConfig = ServerConfig()
    provider: ProviderConfig = ProviderConfig()
    rules: RulesConfig = RulesConfig()
    session_store: SessionStoreConfig = SessionStoreConfig()
    collectors: list[CollectorConfig] = []
    pricing: PricingConfig = PricingConfig()

    @classmethod
    def from_yaml(cls, path: Path | str = "settings.yaml") -> "Settings":
        p = Path(path)
        data: dict[str, Any] = yaml.safe_load(p.read_text()) if p.exists() else {}
        return cls(**data)


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings.from_yaml()
    return _settings
