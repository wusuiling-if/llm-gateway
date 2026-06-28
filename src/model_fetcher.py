import asyncio
import logging
from typing import Optional

import httpx

from src.channel_manager import ChannelManager

logger = logging.getLogger("llm-gateway.model_fetcher")

# Providers without a public /models endpoint — keep a curated fallback list.
# These are refreshed when the gateway is updated, not via API polling.
STATIC_MODELS: dict[str, list[str]] = {
    "anthropic": [
        "claude-opus-4-7",
        "claude-sonnet-4-6",
        "claude-haiku-4-5",
    ],
    "google": [
        "gemini-2.5-pro",
        "gemini-2.5-flash",
        "gemini-2.0-flash",
    ],
}


class ModelFetcher:
    """Background task that periodically pulls model lists from upstream providers."""

    def __init__(self, channel_manager: ChannelManager, interval: int = 3600):
        self.channel_manager = channel_manager
        self.interval = interval
        self._task: Optional[asyncio.Task] = None
        self._client: Optional[httpx.AsyncClient] = None

    async def start(self) -> None:
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(15.0))
        # Fetch immediately on startup, then periodically
        await self._refresh_all()
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None
        if self._client:
            await self._client.aclose()
            self._client = None

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(self.interval)
            await self._refresh_all()

    async def _refresh_all(self) -> None:
        """Fetch models for every channel that has an API key."""
        seen: set[tuple[str, str]] = set()
        for ch in self.channel_manager.channels:
            if not ch.key:
                continue
            cache_key = (ch.provider, ch.base_url)
            if cache_key in seen:
                continue
            seen.add(cache_key)

            models = await self._fetch_models(ch.provider, ch.base_url, ch.key)
            if models is None:
                # Fall back to static list
                models = STATIC_MODELS.get(ch.provider)

            if models:
                self._apply(ch.provider, ch.base_url, models)
                logger.info(
                    "Refreshed %d models for %s (%s)", len(models), ch.provider, ch.base_url
                )

    async def _fetch_models(
        self, provider: str, base_url: str, api_key: str
    ) -> Optional[list[str]]:
        """Try to fetch model list from the provider. Returns None on failure."""
        client = self._client
        if client is None:
            return None

        try:
            if provider == "anthropic":
                return None  # No public /models endpoint

            if provider == "google":
                return await self._fetch_google_models(client, base_url, api_key)

            # OpenAI-compatible providers: GET /v1/models or GET /models
            for path in ("/v1/models", "/models"):
                url = f"{base_url.rstrip('/')}{path}"
                try:
                    resp = await client.get(
                        url,
                        headers={"Authorization": f"Bearer {api_key}"},
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        return self._parse_openai_compat(data)
                except Exception:
                    continue

        except Exception as e:
            logger.warning("Failed to fetch models from %s: %s", provider, e)

        return None

    async def _fetch_google_models(
        self, client: httpx.AsyncClient, base_url: str, api_key: str
    ) -> Optional[list[str]]:
        """Google's model listing: GET /v1beta/models?key={api_key}"""
        url = f"{base_url.rstrip('/')}/models?key={api_key}"
        try:
            resp = await client.get(url)
            if resp.status_code == 200:
                data = resp.json()
                raw = data.get("models", [])
                # Google returns names like "models/gemini-2.5-pro" — strip prefix
                result = []
                for m in raw:
                    name = m.get("name", "")
                    if name.startswith("models/"):
                        name = name[7:]
                    # Filter out tuning jobs and experimental models
                    if name and "tunedModels" not in m.get("name", ""):
                        result.append(name)
                return sorted(result, key=str.lower)
        except Exception as e:
            logger.warning("Failed to fetch Google models: %s", e)
        return None

    @staticmethod
    def _parse_openai_compat(data: dict) -> list[str]:
        raw = data.get("data", [])
        return sorted(
            [m["id"] for m in raw if isinstance(m, dict) and m.get("id")],
            key=str.lower,
        )

    def _apply(self, provider: str, base_url: str, models: list[str]) -> None:
        self.channel_manager.update_models(provider, base_url, models)
