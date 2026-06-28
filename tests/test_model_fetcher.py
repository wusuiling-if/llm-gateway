import pytest

from src.model_fetcher import ModelFetcher, STATIC_MODELS


class TestParseOpenAICompat:
    def test_standard_response(self):
        data = {
            "object": "list",
            "data": [
                {"id": "gpt-4o", "object": "model", "created": 1700000000, "owned_by": "openai"},
                {"id": "gpt-4o-mini", "object": "model", "created": 1700000000, "owned_by": "openai"},
                {"id": "o1", "object": "model", "created": 1700000000, "owned_by": "openai"},
            ],
        }
        result = ModelFetcher._parse_openai_compat(data)
        assert result == ["gpt-4o", "gpt-4o-mini", "o1"]

    def test_empty_response(self):
        assert ModelFetcher._parse_openai_compat({"data": []}) == []

    def test_missing_data_key(self):
        assert ModelFetcher._parse_openai_compat({}) == []


class TestStaticModels:
    def test_anthropic_has_models(self):
        assert "anthropic" in STATIC_MODELS
        assert len(STATIC_MODELS["anthropic"]) >= 3

    def test_all_models_are_strings(self):
        for provider, models in STATIC_MODELS.items():
            for m in models:
                assert isinstance(m, str)
                assert m, f"Empty model name in {provider}"
