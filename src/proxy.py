from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import AsyncIterator, Optional

import httpx

from src.adapters import get_adapter
from src.channel_manager import Channel, ChannelManager
from src.models import ChatCompletionRequest, ChatCompletionResponse, ChatCompletionChunk
from src.routing_engine import RoutingEngine


class GatewayError(Exception):
    def __init__(self, status: int, message: str, provider: str = ""):
        super().__init__(message)
        self.status = status
        self.message = message
        self.provider = provider


class Proxy:
    def __init__(self, channel_manager: ChannelManager, retry_count: int = 3):
        self.channel_manager = channel_manager
        self.retry_count = retry_count
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(60.0, connect=10.0),
                limits=httpx.Limits(max_keepalive_connections=20, max_connections=100),
            )
        return self._client

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    async def chat_completion(
        self, request: ChatCompletionRequest
    ) -> tuple[ChatCompletionResponse, str]:
        channels = await self.channel_manager.get_healthy_channels(request.model)
        ordered = RoutingEngine.select_channels(channels)

        if not ordered:
            raise GatewayError(503, f"No healthy channel available for model '{request.model}'")

        last_error: Optional[GatewayError] = None
        attempts = min(self.retry_count, len(ordered))

        for i in range(attempts):
            ch = ordered[i]
            try:
                response = await self._call_non_stream(request, ch)
                await self.channel_manager.record_success(ch)
                return response, ch.provider
            except GatewayError as e:
                await self.channel_manager.record_failure(ch)
                if not e.provider:
                    e.provider = ch.provider
                last_error = e
            except Exception:
                await self.channel_manager.record_failure(ch)
                last_error = GatewayError(502, f"Upstream error from {ch.provider}", ch.provider)

        raise last_error or GatewayError(502, "All channels failed")

    async def chat_completion_stream(
        self,
        request: ChatCompletionRequest,
        on_provider: Callable[[str], None] | None = None,
    ) -> AsyncIterator[str]:
        channels = await self.channel_manager.get_healthy_channels(request.model)
        ordered = RoutingEngine.select_channels(channels)

        if not ordered:
            yield f"data: {json.dumps({'error': {'message': f'No healthy channel for {request.model}', 'type': 'gateway_error'}})}\n\n"
            yield "data: [DONE]\n\n"
            return

        last_error: Optional[GatewayError] = None
        attempts = min(self.retry_count, len(ordered))

        for i in range(attempts):
            ch = ordered[i]
            if on_provider is not None:
                on_provider(ch.provider)
            try:
                async for chunk in self._call_stream(request, ch):
                    yield chunk
                await self.channel_manager.record_success(ch)
                return
            except GatewayError as e:
                await self.channel_manager.record_failure(ch)
                if not e.provider:
                    e.provider = ch.provider
                last_error = e
            except Exception:
                await self.channel_manager.record_failure(ch)
                last_error = GatewayError(502, f"Upstream stream error from {ch.provider}", ch.provider)

        err = last_error or GatewayError(502, "All channels failed")
        yield f"data: {json.dumps({'error': {'message': err.message, 'type': 'gateway_error'}})}\n\n"
        yield "data: [DONE]\n\n"

    async def _call_non_stream(
        self, request: ChatCompletionRequest, channel: Channel
    ) -> ChatCompletionResponse:
        adapter = get_adapter(channel.provider)
        body = adapter.translate_request(request)
        body["stream"] = False
        url, headers = adapter.prepare_request(
            request.model, channel.key, channel.base_url, stream=False
        )

        client = await self._get_client()
        resp = await client.post(url, json=body, headers=headers)

        if resp.status_code >= 400:
            raise GatewayError(resp.status_code, resp.text[:500], channel.provider)

        data = resp.json()
        return adapter.translate_response(data, request.model)

    async def _call_stream(
        self, request: ChatCompletionRequest, channel: Channel
    ) -> AsyncIterator[str]:
        adapter = get_adapter(channel.provider)
        body = adapter.translate_request(request)
        body["stream"] = True
        url, headers = adapter.prepare_request(
            request.model, channel.key, channel.base_url, stream=True
        )

        client = await self._get_client()
        async with client.stream("POST", url, json=body, headers=headers) as resp:
            if resp.status_code >= 400:
                body_text = await resp.aread()
                raise GatewayError(resp.status_code, body_text.decode()[:500])

            model = request.model
            chunk_id = f"chatcmpl-{int(time.time() * 1000)}"
            async for line in resp.aiter_lines():
                raw = adapter.parse_stream_line(line)
                if raw is None:
                    continue
                sse_chunk = adapter.translate_stream_chunk(raw, model)
                if sse_chunk is None:
                    continue
                sse_chunk.id = chunk_id
                yield f"data: {sse_chunk.model_dump_json()}\n\n"
            yield "data: [DONE]\n\n"
