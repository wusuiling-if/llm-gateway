import pytest

from src.adapters.gemini_adapter import GeminiAdapter
from src.models import ChatCompletionRequest, Message


class TestGeminiAdapter:
    def setup_method(self):
        self.adapter = GeminiAdapter()

    def test_translate_request_simple(self):
        req = ChatCompletionRequest(
            model="gemini-2.5-flash",
            messages=[Message(role="user", content="hello")],
        )
        body = self.adapter.translate_request(req)
        assert body["contents"] == [{"role": "user", "parts": [{"text": "hello"}]}]

    def test_translate_request_with_system(self):
        req = ChatCompletionRequest(
            model="gemini-2.5-flash",
            messages=[
                Message(role="system", content="you are helpful"),
                Message(role="user", content="hi"),
            ],
        )
        body = self.adapter.translate_request(req)
        assert "systemInstruction" in body
        assert body["systemInstruction"]["parts"][0]["text"] == "you are helpful"
        assert len(body["contents"]) == 1

    def test_translate_request_assistant_role(self):
        req = ChatCompletionRequest(
            model="gemini-2.5-flash",
            messages=[
                Message(role="user", content="hello"),
                Message(role="assistant", content="hi there"),
            ],
        )
        body = self.adapter.translate_request(req)
        assert body["contents"][1]["role"] == "model"

    def test_translate_request_generation_config(self):
        req = ChatCompletionRequest(
            model="gemini-2.5-flash",
            messages=[Message(role="user", content="hello")],
            temperature=0.5,
            max_tokens=100,
            top_p=0.9,
            stop=["END"],
        )
        body = self.adapter.translate_request(req)
        gc = body["generationConfig"]
        assert gc["temperature"] == 0.5
        assert gc["maxOutputTokens"] == 100
        assert gc["topP"] == 0.9
        assert gc["stopSequences"] == ["END"]

    def test_translate_response(self):
        raw = {
            "candidates": [
                {
                    "content": {"role": "model", "parts": [{"text": "Hello!"}]},
                    "finishReason": "STOP",
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 10,
                "candidatesTokenCount": 5,
                "totalTokenCount": 15,
            },
        }
        resp = self.adapter.translate_response(raw, "gemini-2.5-flash")
        assert resp.choices[0].message.content == "Hello!"
        assert resp.choices[0].finish_reason == "stop"
        assert resp.usage.prompt_tokens == 10
        assert resp.usage.completion_tokens == 5

    def test_translate_stream_chunk(self):
        raw = {
            "candidates": [
                {"content": {"role": "model", "parts": [{"text": "Hi"}]}, "finishReason": None}
            ]
        }
        chunk = self.adapter.translate_stream_chunk(raw, "gemini-2.5-flash")
        assert chunk is not None
        assert chunk.choices[0].delta["content"] == "Hi"

    def test_translate_stream_chunk_finish(self):
        raw = {
            "candidates": [
                {
                    "content": {"role": "model", "parts": [{"text": ""}]},
                    "finishReason": "STOP",
                }
            ]
        }
        chunk = self.adapter.translate_stream_chunk(raw, "gemini-2.5-flash")
        assert chunk is not None
        assert chunk.choices[0].finish_reason == "stop"

    def test_prepare_request_non_stream(self):
        url, headers = self.adapter.prepare_request(
            "gemini-2.5-flash", "my-key", "https://generativelanguage.googleapis.com/v1beta", False
        )
        assert "generateContent" in url
        assert "streamGenerateContent" not in url
        assert "key=my-key" in url
        assert "model" not in url.lower().replace("models", "")  # model word replaced in path

    def test_prepare_request_stream(self):
        url, headers = self.adapter.prepare_request(
            "gemini-2.5-flash", "my-key", "https://generativelanguage.googleapis.com/v1beta", True
        )
        assert "streamGenerateContent" in url
        assert "key=my-key" in url

    def test_parse_stream_line_valid_json(self):
        result = self.adapter.parse_stream_line('{"candidates": []}')
        assert result == {"candidates": []}

    def test_parse_stream_line_empty(self):
        assert self.adapter.parse_stream_line("") is None
        assert self.adapter.parse_stream_line("  ") is None

    def test_parse_stream_line_array_delimiters(self):
        assert self.adapter.parse_stream_line("[") is None
        assert self.adapter.parse_stream_line("]") is None
        assert self.adapter.parse_stream_line(",") is None
