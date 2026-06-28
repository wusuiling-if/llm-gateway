from __future__ import annotations

from abc import ABC, abstractmethod
from typing import AsyncIterator

from src.models import ChatCompletionRequest, ChatCompletionResponse, ChatCompletionChunk


class BaseAdapter(ABC):
    @abstractmethod
    def translate_request(self, request: ChatCompletionRequest) -> dict:
        """Convert OpenAI-format request to provider-native request body."""

    @abstractmethod
    def translate_response(self, raw: dict, model: str) -> ChatCompletionResponse:
        """Convert provider-native response to OpenAI-format response."""

    @abstractmethod
    def translate_stream_chunk(self, raw: dict, model: str) -> ChatCompletionChunk | None:
        """Convert one SSE line from the provider into an OpenAI-format chunk.
        Returns None if the line should be skipped."""

    def prepare_request(
        self, model: str, api_key: str, base_url: str, stream: bool
    ) -> tuple[str, dict[str, str]]:
        """Return (url, headers) for an upstream request."""
        return self.get_url(base_url), self.get_headers(api_key)

    def parse_stream_line(self, line: str) -> dict | None:
        """Parse one line from an SSE stream. Returns None if the line should be skipped."""
        if not line.startswith("data: "):
            return None
        data_str = line[6:]
        if data_str.strip() == "[DONE]":
            return None
        try:
            import json
            return json.loads(data_str)
        except (json.JSONDecodeError, ValueError):
            return None

    def get_headers(self, api_key: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

    def get_url(self, base_url: str) -> str:
        return f"{base_url.rstrip('/')}/chat/completions"
