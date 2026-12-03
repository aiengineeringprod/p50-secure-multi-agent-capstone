"""Provider factory. MODEL_PROVIDER=fixture is the default and makes no network calls."""

from __future__ import annotations

from ..config import Settings
from .base import ModelProvider
from .fixture import FixtureProvider


def build_provider(settings: Settings) -> ModelProvider:
    if settings.model_provider == "azure":
        from .azure import AzureProvider

        return AzureProvider(
            endpoint=settings.azure_endpoint,
            chat_deployment=settings.azure_chat_deployment,
            embedding_deployment=settings.azure_embedding_deployment,
            api_version=settings.azure_api_version,
            api_key=settings.azure_api_key,
        )
    return FixtureProvider()
