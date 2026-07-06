import os
import re
from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, Field, field_validator


class ChannelConfig(BaseModel):
    key: str = ""
    weight: int = 10
    priority: int = 1
    models: list[str] = Field(default_factory=list)

    @field_validator("key", mode="before")
    @classmethod
    def _empty_missing_key(cls, value):
        return value or ""


class ProviderConfig(BaseModel):
    name: str
    base_url: str
    channels: list[ChannelConfig]


class RoutingConfig(BaseModel):
    retry_count: int = 3
    cooldown_seconds: int = 30
    health_check_interval: int = 60
    max_failures: int = 3
    auto_fetch_models: bool = True
    model_refresh_interval: int = 3600


class ServerConfig(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8000


class AppConfig(BaseModel):
    providers: list[ProviderConfig]
    routing: RoutingConfig = Field(default_factory=RoutingConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)


def _expand_env(value: str) -> str:
    """Expand ${VAR_NAME} references in a string using environment variables."""

    def replacer(match: re.Match) -> str:
        var = match.group(1)
        return os.environ.get(var, "")

    return re.sub(r"\$\{(\w+)\}", replacer, value)


CONFIG_PATH = Path(os.environ.get("GATEWAY_CONFIG", "config.yaml"))


def load_config(path: Optional[Path] = None) -> AppConfig:
    path = path or CONFIG_PATH
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")
    raw = path.read_text()
    expanded = _expand_env(raw)
    data = yaml.safe_load(expanded)
    return AppConfig(**data)
