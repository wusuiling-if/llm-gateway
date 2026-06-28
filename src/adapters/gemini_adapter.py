from __future__ import annotations

import json
import time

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


class GeminiAdapter(BaseAdapter):
    """Translates OpenAI ChatCompletions ↔ Google Gemini API (generateContent)."""

    def translate_request(self, request: ChatCompletionRequest) -> dict:
        system_msgs = [m for m in request.messages if m.role == "system"]
        chat_msgs = [m for m in request.messages if m.role != "system"]

        contents = []
        for m in chat_msgs:
            role = "model" if m.role == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": m.content}]})

        body: dict = {"contents": contents}

        if system_msgs:
            body["systemInstruction"] = {
                "parts": [{"text": " ".join(m.content for m in system_msgs)}]
            }

        generation_config: dict = {}
        if request.temperature is not None:
            generation_config["temperature"] = request.temperature
        if request.max_tokens is not None:
            generation_config["maxOutputTokens"] = request.max_tokens
        if request.top_p is not None:
            generation_config["topP"] = request.top_p
        if request.stop:
            generation_config["stopSequences"] = request.stop
        if generation_config:
            body["generationConfig"] = generation_config

        return body

    def translate_response(self, raw: dict, model: str) -> ChatCompletionResponse:
        candidates = raw.get("candidates", [])
        text = ""
        finish_reason = "stop"
        if candidates:
            c = candidates[0]
            content = c.get("content", {})
            parts = content.get("parts", [])
            text = "".join(p.get("text", "") for p in parts)
            finish_reason = (c.get("finishReason") or "stop").lower()

        usage_raw = raw.get("usageMetadata", {})
        return ChatCompletionResponse(
            id=raw.get("responseId", ""),
            created=int(time.time()),
            model=model,
            choices=[
                Choice(
                    index=0,
                    message=Message(role="assistant", content=text),
                    finish_reason=finish_reason,
                )
            ],
            usage=Usage(
                prompt_tokens=usage_raw.get("promptTokenCount", 0),
                completion_tokens=usage_raw.get("candidatesTokenCount", 0),
                total_tokens=usage_raw.get("totalTokenCount", 0),
            ),
        )

    def translate_stream_chunk(self, raw: dict, model: str) -> ChatCompletionChunk | None:
        candidates = raw.get("candidates", [])
        if not candidates:
            return None
        c = candidates[0]
        content = c.get("content", {})
        parts = content.get("parts", [])
        text = "".join(p.get("text", "") for p in parts)

        finish_reason = None
        if c.get("finishReason"):
            finish_reason = c["finishReason"].lower()

        return ChatCompletionChunk(
            id="",
            created=int(time.time()),
            model=model,
            choices=[
                DeltaChoice(
                    index=0,
                    delta={"content": text} if text else {},
                    finish_reason=finish_reason,
                )
            ],
        )

    def prepare_request(
        self, model: str, api_key: str, base_url: str, stream: bool
    ) -> tuple[str, dict[str, str]]:
        suffix = "streamGenerateContent" if stream else "generateContent"
        url = f"{base_url.rstrip('/')}/models/{model}:{suffix}?key={api_key}"
        headers = {"Content-Type": "application/json"}
        return url, headers

    def parse_stream_line(self, line: str) -> dict | None:
        """Gemini streams raw JSON objects, one per line (not SSE)."""
        stripped = line.strip()
        if not stripped or stripped in (",", "[", "]"):
            return None
        try:
            return json.loads(stripped)
        except (json.JSONDecodeError, ValueError):
            return None
