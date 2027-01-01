"""Factory: pick the adapter for a model profile.

To add a provider, write a `Provider` subclass and register it in ADAPTERS.
"""

from assistant.providers.anthropic import AnthropicProvider
from assistant.providers.base import ModelConfig, Provider, ProviderError
from assistant.providers.openai import OpenAIProvider

ADAPTERS: dict[str, type[Provider]] = {
    "anthropic": AnthropicProvider,
    "openai": OpenAIProvider,
}


def create_provider(config: ModelConfig) -> Provider:
    if config.provider not in ADAPTERS:
        raise ProviderError(
            f"{config.name}: unknown provider {config.provider!r}, "
            f"expected one of: {', '.join(ADAPTERS)}",
            fatal=True,
        )
    return ADAPTERS[config.provider](config)
