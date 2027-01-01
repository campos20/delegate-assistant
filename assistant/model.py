"""Thin wrapper over the Anthropic API: one structured request, with usage, cost and latency."""

import time
import tomllib
from pathlib import Path

import anthropic
from pydantic import BaseModel, ValidationError

CONFIG_PATH = Path(__file__).parent.parent / "config.toml"


class Prices(BaseModel):
    input: float
    cache_write: float
    cache_read: float
    output: float


class ModelConfig(BaseModel):
    model: str
    effort: str
    max_tokens: int
    prices: Prices


class Usage(BaseModel):
    input: int = 0
    cache_write: int = 0
    cache_read: int = 0
    output: int = 0

    def cost(self, prices: Prices) -> float:
        return sum(getattr(self, k) * getattr(prices, k) for k in Usage.model_fields) / 1_000_000


class Reply[T: BaseModel](BaseModel):
    """`output` is None when the request failed; `error` then says why."""

    output: T | None
    error: str | None
    model: str
    usage: Usage
    cost: float
    latency: float


def load_config(name: str) -> ModelConfig:
    return ModelConfig.model_validate(tomllib.loads(CONFIG_PATH.read_text())[name])


def request(config: ModelConfig, system: str, user: str, schema: type[BaseModel]) -> dict:
    return {
        "model": config.model,
        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": user}],
        "output_config": {
            "effort": config.effort,
            "format": {"type": "json_schema", "schema": schema.model_json_schema()},
        },
    }


def ask[T: BaseModel](
    client: anthropic.Anthropic, config: ModelConfig, system: str, user: str, schema: type[T]
) -> Reply[T]:
    # No server-side fallback model: an eval must not mix answers from different models.
    start = time.monotonic()
    try:
        message = client.messages.create(
            max_tokens=config.max_tokens, **request(config, system, user, schema)
        )
    except anthropic.APIError as e:  # after the SDK's own retries; don't lose a paid eval run
        return Reply[schema](
            output=None,
            error=f"{type(e).__name__}: {e.message}",
            model=config.model,
            usage=Usage(),
            cost=0,
            latency=time.monotonic() - start,
        )
    latency = time.monotonic() - start
    usage = Usage(
        input=message.usage.input_tokens,
        cache_write=message.usage.cache_creation_input_tokens or 0,
        cache_read=message.usage.cache_read_input_tokens or 0,
        output=message.usage.output_tokens,
    )
    output, error = None, None
    if message.stop_reason != "end_turn":
        error = f"stop_reason: {message.stop_reason}"
    else:
        text = "".join(block.text for block in message.content if block.type == "text")
        try:
            output = schema.model_validate_json(text)
        except ValidationError as e:
            error = f"invalid output: {e.error_count()} validation errors"
    return Reply[schema](
        output=output,
        error=error,
        model=message.model,
        usage=usage,
        cost=usage.cost(config.prices),
        latency=latency,
    )


def count_tokens(
    client: anthropic.Anthropic,
    config: ModelConfig,
    system: str,
    user: str,
    schema: type[BaseModel],
) -> int:
    """Free of charge, but needs credentials."""
    return client.messages.count_tokens(**request(config, system, user, schema)).input_tokens
