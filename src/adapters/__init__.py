from src.adapters.base import BaseAdapter
from src.adapters.openai_adapter import OpenAIAdapter
from src.adapters.anthropic_adapter import AnthropicAdapter
from src.adapters.gemini_adapter import GeminiAdapter

ADAPTERS: dict[str, BaseAdapter] = {
    "openai": OpenAIAdapter(),
    "deepseek": OpenAIAdapter(),
    "groq": OpenAIAdapter(),
    "openrouter": OpenAIAdapter(),
    "together": OpenAIAdapter(),
    "mistral": OpenAIAdapter(),
    "ollama": OpenAIAdapter(),
    "anthropic": AnthropicAdapter(),
    "google": GeminiAdapter(),
}


def get_adapter(name: str) -> BaseAdapter:
    adapter = ADAPTERS.get(name)
    if adapter is None:
        raise ValueError(f"Unknown provider: {name}")
    return adapter
