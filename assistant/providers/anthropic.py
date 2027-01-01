import anthropic
from pydantic import BaseModel

from assistant.providers.base import (
    Completion,
    ModelConfig,
    Provider,
    ProviderError,
    Usage,
    api_key,
)

FATAL = (
    anthropic.AuthenticationError,
    anthropic.PermissionDeniedError,
    anthropic.NotFoundError,
)


class AnthropicProvider(Provider):
    def __init__(self, config: ModelConfig):
        super().__init__(config)
        self.client = anthropic.Anthropic(
            api_key=api_key("ANTHROPIC_API_KEY"),
            timeout=config.timeout,
            max_retries=config.max_retries,
        )

    def _request(self, system: str, user: str, schema: type[BaseModel]) -> dict:
        return {
            "model": self.config.model,
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user}],
            "output_config": {
                "effort": self.config.effort,
                "format": {"type": "json_schema", "schema": schema.model_json_schema()},
            },
        }

    def complete(self, system: str, user: str, schema: type[BaseModel]) -> Completion:
        # No server-side fallback model: an eval must not mix answers from different models.
        try:
            message = self.client.messages.create(
                max_tokens=self.config.max_tokens, **self._request(system, user, schema)
            )
        except anthropic.APIError as e:
            raise _error(e) from e
        done = message.stop_reason == "end_turn"
        return Completion(
            text="".join(block.text for block in message.content if block.type == "text"),
            error=None if done else f"stop_reason: {message.stop_reason}",
            model=message.model,
            usage=Usage(
                input=message.usage.input_tokens,
                cache_write=message.usage.cache_creation_input_tokens or 0,
                cache_read=message.usage.cache_read_input_tokens or 0,
                output=message.usage.output_tokens,
            ),
        )

    def count_tokens(self, system: str, user: str, schema: type[BaseModel]) -> int:
        try:
            request = self._request(system, user, schema)
            return self.client.messages.count_tokens(**request).input_tokens
        except anthropic.APIError as e:
            raise _error(e) from e


def _error(e: anthropic.APIError) -> ProviderError:
    return ProviderError(f"{type(e).__name__}: {e.message}", fatal=isinstance(e, FATAL))
