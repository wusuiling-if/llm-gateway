from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field

from src.config import AppConfig, ChannelConfig


@dataclass
class Channel:
    provider: str
    base_url: str
    key: str
    weight: int
    priority: int
    models: list[str]
    failures: int = 0
    cooldown_until: float = 0.0
    total_requests: int = 0
    success_count: int = 0

    @property
    def healthy(self) -> bool:
        if self.cooldown_until > time.monotonic():
            return False
        return True

    def record_success(self) -> None:
        self.total_requests += 1
        self.success_count += 1
        self.failures = 0

    def record_failure(self, max_failures: int, cooldown_seconds: int) -> None:
        self.total_requests += 1
        self.failures += 1
        if self.failures >= max_failures:
            self.cooldown_until = time.monotonic() + cooldown_seconds

    def supports_model(self, model: str) -> bool:
        if not self.models:
            return True
        return model in self.models


class ChannelManager:
    def __init__(self, config: AppConfig):
        self.channels: list[Channel] = []
        self._lock = asyncio.Lock()
        for provider in config.providers:
            for ch in provider.channels:
                self.channels.append(
                    Channel(
                        provider=provider.name,
                        base_url=provider.base_url,
                        key=ch.key,
                        weight=ch.weight,
                        priority=ch.priority,
                        models=ch.models,
                    )
                )
        self.max_failures = config.routing.max_failures
        self.cooldown_seconds = config.routing.cooldown_seconds

    async def get_healthy_channels(self, model: str) -> list[Channel]:
        async with self._lock:
            return [
                ch
                for ch in self.channels
                if ch.healthy and ch.supports_model(model) and ch.key
            ]

    async def record_success(self, channel: Channel) -> None:
        async with self._lock:
            channel.record_success()

    async def record_failure(self, channel: Channel) -> None:
        async with self._lock:
            channel.record_failure(self.max_failures, self.cooldown_seconds)

    def get_all_models(self) -> list[tuple[str, str]]:
        """Return list of (provider_name, model_name) tuples."""
        result = []
        for ch in self.channels:
            for model in ch.models:
                result.append((ch.provider, model))
        return result

    def update_models(self, provider: str, base_url: str, models: list[str]) -> None:
        """Atomically replace the model list for all channels matching provider+base_url."""
        for ch in self.channels:
            if ch.provider == provider and ch.base_url == base_url:
                ch.models = list(models)

    def stats(self) -> list[dict]:
        return [
            {
                "provider": ch.provider,
                "models": ch.models,
                "healthy": ch.healthy,
                "failures": ch.failures,
                "total_requests": ch.total_requests,
                "success_count": ch.success_count,
            }
            for ch in self.channels
        ]
