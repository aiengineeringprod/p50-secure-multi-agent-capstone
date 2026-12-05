import json
from types import SimpleNamespace

import httpx
import pytest
from azure.core.exceptions import ClientAuthenticationError

from app.providers import azure
from app.providers.base import EMBEDDING_DIMENSIONS, ProviderUnavailable


def provider(**changes):
    settings = {
        "endpoint": "https://unit-test.openai.azure.com",
        "chat_deployment": "chat",
        "embedding_deployment": "embedding",
        "api_version": "2024-10-21",
        "api_key": "test-key-not-a-credential",
    }
    return azure.AzureProvider(**(settings | changes))


async def test_key_auth_and_database_compatible_embedding_dimensions():
    def respond(request):
        assert request.headers["api-key"] == "test-key-not-a-credential"
        assert "Authorization" not in request.headers
        assert json.loads(request.content)["dimensions"] == EMBEDDING_DIMENSIONS
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.0] * EMBEDDING_DIMENSIONS}]})

    client = provider(transport=httpx.MockTransport(respond))
    try:
        vectors = await client.embed(["an approved document"])
        assert len(vectors) == 1
        assert len(vectors[0]) == EMBEDDING_DIMENSIONS
    finally:
        await client.aclose()


async def test_managed_identity_is_used_for_chat_and_embeddings_and_closed(monkeypatch):
    class Credential:
        closed = False
        calls = 0

        async def get_token(self, scope):
            assert scope == "https://cognitiveservices.azure.com/.default"
            self.calls += 1
            return SimpleNamespace(token="test-bearer-not-a-credential")

        async def close(self):
            self.closed = True

    credential = Credential()
    monkeypatch.setattr(azure, "DefaultAzureCredential", lambda: credential)

    def respond(request):
        assert request.headers["Authorization"] == "Bearer test-bearer-not-a-credential"
        assert "api-key" not in request.headers
        if "/embeddings" in request.url.path:
            return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.0] * EMBEDDING_DIMENSIONS}]})
        return httpx.Response(
            200,
            json={
                "usage": {"total_tokens": 20},
                "choices": [{"message": {"content": '{"text":"Answer [source]"}'}}],
            },
        )

    client = provider(api_key="", transport=httpx.MockTransport(respond))
    try:
        await client.embed(["document"])
        result = await client.draft("question", [], False)
        assert result.text == "Answer [source]"
        assert result.tokens == 20
    finally:
        await client.aclose()
    assert credential.calls == 2
    assert credential.closed


async def test_identity_failure_is_explicit_and_never_falls_back_to_fixture(monkeypatch):
    class Credential:
        async def get_token(self, scope):
            raise ClientAuthenticationError("test credential unavailable")

        async def close(self):
            pass

    monkeypatch.setattr(azure, "DefaultAzureCredential", Credential)
    client = provider(api_key="")
    try:
        with pytest.raises(ProviderUnavailable, match="Azure OpenAI request failed"):
            await client.embed(["document"])
    finally:
        await client.aclose()


async def test_incompatible_embedding_response_is_refused():
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={"data": [{"index": 0, "embedding": [0.0] * 1536}]},
        )
    )
    client = provider(transport=transport)
    try:
        with pytest.raises(ProviderUnavailable, match="incompatible embedding dimensions"):
            await client.embed(["document"])
    finally:
        await client.aclose()


@pytest.mark.parametrize("field", ["endpoint", "chat_deployment", "embedding_deployment"])
def test_missing_deployments_fail_before_network_access(field):
    with pytest.raises(ProviderUnavailable, match="requires an endpoint"):
        provider(**{field: ""})
