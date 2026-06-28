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


class OpenAIAdapter(BaseAdapter):
    """Passthrough adapter for OpenAI-compatible providers (OpenAI, DeepSeek, Groq, etc.)."""

    def translate_request(self, request: ChatCompletionRequest) -> dict:
        body = request.model_dump(exclude_none=True)
        return body

    def translate_response(self, raw: dict, model: str) -> ChatCompletionResponse:
        return ChatCompletionResponse(
            id=raw.get("id", ""),
            created=raw.get("created", int(time.time())),
            model=model,
            choices=[
                Choice(
                    index=c.get("index", 0),
                    message=Message(**c["message"]),
                    finish_reason=c.get("finish_reason", "stop"),
                )
                for c in raw.get("choices", [])
            ],
            usage=Usage(**raw.get("usage", {})),
        )

    def translate_stream_chunk(self, raw: dict, model: str) -> ChatCompletionChunk | None:
        choices = raw.get("choices", [])
        if not choices:
            return None
        return ChatCompletionChunk(
            id=raw.get("id", ""),
            created=raw.get("created", int(time.time())),
            model=model,
            choices=[
                DeltaChoice(
                    index=c.get("index", 0),
                    delta=c.get("delta", {}),
                    finish_reason=c.get("finish_reason"),
                )
                for c in choices
            ],
        )
