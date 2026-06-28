import pytest

from src.adapters.openai_adapter import OpenAIAdapter
from src.adapters.anthropic_adapter import AnthropicAdapter
from src.models import ChatCompletionRequest, Message


class TestOpenAIAdapter:
    def setup_method(self):
        self.adapter = OpenAIAdapter()

    def test_translate_request_passthrough(self):
        req = ChatCompletionRequest(
            model="gpt-4o",
            messages=[Message(role="user", content="hello")],
            stream=False,
        )
        body = self.adapter.translate_request(req)
        assert body["model"] == "gpt-4o"
        assert body["messages"][0]["content"] == "hello"
        assert body["stream"] is False

    def test_translate_response(self):
        raw = {
            "id": "chatcmpl-123",
            "created": 1700000000,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "hi"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        }
        resp = self.adapter.translate_response(raw, "gpt-4o")
        assert resp.id == "chatcmpl-123"
        assert resp.choices[0].message.content == "hi"
        assert resp.usage.total_tokens == 15

    def test_translate_stream_chunk(self):
        raw = {
            "id": "chatcmpl-123",
            "created": 1700000000,
            "choices": [{"index": 0, "delta": {"content": "hello"}, "finish_reason": None}],
        }
        chunk = self.adapter.translate_stream_chunk(raw, "gpt-4o")
        assert chunk is not None
        assert chunk.choices[0].delta["content"] == "hello"


class TestAnthropicAdapter:
    def setup_method(self):
        self.adapter = AnthropicAdapter()

    def test_translate_request_basic(self):
        req = ChatCompletionRequest(
            model="claude-sonnet-4-6",
            messages=[Message(role="user", content="hello")],
            stream=False,
        )
        body = self.adapter.translate_request(req)
        assert body["model"] == "claude-sonnet-4-6"
        assert body["messages"][0]["role"] == "user"
        assert body["messages"][0]["content"] == "hello"
        assert body["stream"] is False

    def test_translate_request_with_system_message(self):
        req = ChatCompletionRequest(
            model="claude-sonnet-4-6",
            messages=[
                Message(role="system", content="you are helpful"),
                Message(role="user", content="hello"),
            ],
        )
        body = self.adapter.translate_request(req)
        assert body["system"] == "you are helpful"
        assert len(body["messages"]) == 1

    def test_translate_request_stop_sequences(self):
        req = ChatCompletionRequest(
            model="claude-sonnet-4-6",
            messages=[Message(role="user", content="hello")],
            stop=["END"],
        )
        body = self.adapter.translate_request(req)
        assert body["stop_sequences"] == ["END"]

    def test_translate_response(self):
        raw = {
            "id": "msg_123",
            "content": [{"type": "text", "text": "Hello!"}],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
        resp = self.adapter.translate_response(raw, "claude-sonnet-4-6")
        assert resp.choices[0].message.content == "Hello!"
        assert resp.usage.prompt_tokens == 10
        assert resp.usage.completion_tokens == 5
        assert resp.usage.total_tokens == 15

    def test_translate_stream_chunk_content_block_delta(self):
        raw = {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hi"}}
        chunk = self.adapter.translate_stream_chunk(raw, "claude-sonnet-4-6")
        assert chunk is not None
        assert chunk.choices[0].delta["content"] == "Hi"

    def test_translate_stream_chunk_message_start_is_none(self):
        raw = {"type": "message_start", "message": {}}
        chunk = self.adapter.translate_stream_chunk(raw, "claude-sonnet-4-6")
        assert chunk is None

    def test_get_headers(self):
        headers = self.adapter.get_headers("my-key")
        assert headers["x-api-key"] == "my-key"

    def test_get_url(self):
        url = self.adapter.get_url("https://api.anthropic.com")
        assert url == "https://api.anthropic.com/v1/messages"
