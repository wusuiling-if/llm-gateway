from __future__ import annotations

import json
import time
from typing import AsyncIterator

from src.adapters.base import BaseAdapter
from src.models import (
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatCompletionChunk,
    DeltaChoice,
    Choice,
    Message,
    Usage,
)


class AnthropicAdapter(BaseAdapter):
    """Translates OpenAI ChatCompletions format ↔ Anthropic Messages API."""

    def translate_request(self, request: ChatCompletionRequest) -> dict:
        system_msgs = [m.content for m in request.messages if m.role == "system"]
        chat_msgs = [m for m in request.messages if m.role != "system"]

        body: dict = {
            "model": request.model,
            "messages": [{"role": m.role, "content": m.content} for m in chat_msgs],
            "max_tokens": request.max_tokens or 4096,
            "stream": request.stream,
        }
        if system_msgs:
            body["system"] = system_msgs[0] if len(system_msgs) == 1 else system_msgs
        if request.temperature is not None:
            body["temperature"] = request.temperature
        if request.top_p is not None:
            body["top_p"] = request.top_p
        if request.stop:
            body["stop_sequences"] = request.stop
        return body

    def translate_response(self, raw: dict, model: str) -> ChatCompletionResponse:
        content = raw.get("content", [])
        text = "".join(block.get("text", "") for block in content if block.get("type") == "text")

        usage = raw.get("usage", {})
        return ChatCompletionResponse(
            id=raw.get("id", ""),
            created=int(time.time()),
            model=model,
            choices=[
                Choice(
                    index=0,
                    message=Message(role="assistant", content=text),
                    finish_reason=raw.get("stop_reason", "stop"),
                )
            ],
            usage=Usage(
                prompt_tokens=usage.get("input_tokens", 0),
                completion_tokens=usage.get("output_tokens", 0),
                total_tokens=usage.get("input_tokens", 0) + usage.get("output_tokens", 0),
            ),
        )

    def translate_stream_chunk(self, raw: dict, model: str) -> ChatCompletionChunk | None:
        event_type = raw.get("type", "")

        if event_type == "content_block_delta":
            delta = raw.get("delta", {})
            text = delta.get("text", "")
            return ChatCompletionChunk(
                id="",
                created=int(time.time()),
                model=model,
                choices=[DeltaChoice(index=0, delta={"content": text})],
            )

        if event_type == "message_delta":
            usage = raw.get("usage", {})
            delta = {}
            if "stop_reason" in raw:
                delta["finish_reason"] = raw["stop_reason"]
            return ChatCompletionChunk(
                id="",
                created=int(time.time()),
                model=model,
                choices=[DeltaChoice(index=0, delta=delta, finish_reason=raw.get("stop_reason"))],
            )

        if event_type == "message_start":
            return None

        return None

    def get_headers(self, api_key: str) -> dict[str, str]:
        return {
            "x-api-key": api_key,
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
        }

    def get_url(self, base_url: str) -> str:
        return f"{base_url.rstrip('/')}/v1/messages"
