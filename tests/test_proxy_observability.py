import pytest

from src.channel_manager import ChannelManager
from src.config import AppConfig, ChannelConfig, ProviderConfig
from src.models import ChatCompletionRequest, ChatCompletionResponse, Choice, Message, Usage
from src.proxy import GatewayError, Proxy


def make_proxy(provider="openai"):
    config = AppConfig(
        providers=[
            ProviderConfig(
                name=provider,
                base_url="https://example.com/v1",
                channels=[
                    ChannelConfig(
                        key="test-key",
                        models=["gpt-4o-mini"],
                    )
                ],
            )
        ]
    )
    return Proxy(ChannelManager(config), retry_count=1)


def make_request():
    return ChatCompletionRequest(
        model="gpt-4o-mini",
        messages=[Message(role="user", content="hi")],
    )


@pytest.mark.asyncio
async def test_chat_completion_returns_provider_on_success(monkeypatch):
    proxy = make_proxy()

    async def fake_call(request, channel):
        return ChatCompletionResponse(
            id="chatcmpl-test",
            created=1,
            model=request.model,
            choices=[
                Choice(
                    message=Message(role="assistant", content="hello"),
                )
            ],
            usage=Usage(prompt_tokens=1, completion_tokens=2, total_tokens=3),
        )

    monkeypatch.setattr(proxy, "_call_non_stream", fake_call)

    response, provider = await proxy.chat_completion(make_request())

    assert response.usage.total_tokens == 3
    assert provider == "openai"


@pytest.mark.asyncio
async def test_chat_completion_error_keeps_provider(monkeypatch):
    proxy = make_proxy(provider="deepseek")

    async def fake_call(request, channel):
        raise GatewayError(500, "upstream failed")

    monkeypatch.setattr(proxy, "_call_non_stream", fake_call)

    with pytest.raises(GatewayError) as exc:
        await proxy.chat_completion(make_request())

    assert exc.value.provider == "deepseek"
