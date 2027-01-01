import openai
from pydantic import BaseModel

from assistant.providers.base import (
    Completion,
    ModelConfig,
    Provider,
    ProviderError,
    Usage,
    api_key,
)

FATAL = (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError)


class OpenAIProvider(Provider):
    def __init__(self, config: ModelConfig):
        super().__init__(config)
        self.client = openai.OpenAI(
            api_key=api_key("OPENAI_API_KEY"),
            timeout=config.timeout,
            max_retries=config.max_retries,
        )

    def _request(self, system: str, user: str, schema: type[BaseModel]) -> dict:
        return {
            "model": self.config.model,
            "input": [
                {
                    "role": "developer",
                    "content": [
                        {
                            "type": "input_text",
                            "text": system,
                            # The default breakpoint is after the question, whose prefix is
                            # never reused. Supported by GPT-5.6 and later.
                            "prompt_cache_breakpoint": {"mode": "explicit"},
                        }
                    ],
                },
                {"role": "user", "content": user},
            ],
            "reasoning": {"effort": self.config.effort},
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": schema.__name__,
                    "strict": True,
                    "schema": schema.model_json_schema(),
                }
            },
        }

    def complete(self, system: str, user: str, schema: type[BaseModel]) -> Completion:
        try:
            response = self.client.responses.create(
                max_output_tokens=self.config.max_tokens,
                prompt_cache_options={"mode": "explicit"},
                store=False,
                **self._request(system, user, schema),
            )
        except openai.APIError as e:
            raise _error(e) from e
        parts = [
            part for item in response.output if item.type == "message" for part in item.content
        ]
        error = None
        if response.status != "completed":
            reason = response.incomplete_details and response.incomplete_details.reason
            error = f"status: {response.status} ({reason})"
        elif any(part.type == "refusal" for part in parts):
            error = "refusal"
        return Completion(
            text=response.output_text,
            error=error,
            model=response.model,
            usage=_usage(response.usage),
        )

    def count_tokens(self, system: str, user: str, schema: type[BaseModel]) -> int:
        try:
            request = self._request(system, user, schema)
            return self.client.responses.input_tokens.count(**request).input_tokens
        except openai.APIError as e:
            raise _error(e) from e


def _usage(usage) -> Usage:
    if usage is None:
        return Usage()
    read = usage.input_tokens_details.cached_tokens or 0
    write = getattr(usage.input_tokens_details, "cache_write_tokens", None) or 0
    return Usage(
        input=usage.input_tokens - read - write,
        cache_write=write,
        cache_read=read,
        output=usage.output_tokens,
    )


def _error(e: openai.APIError) -> ProviderError:
    return ProviderError(f"{type(e).__name__}: {e.message}", fatal=isinstance(e, FATAL))
