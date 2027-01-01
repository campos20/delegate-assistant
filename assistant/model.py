"""Model profiles, and one validated request with its usage, cost and latency."""

import time
import tomllib
from pathlib import Path

from pydantic import BaseModel, ValidationError

from assistant.providers.base import ModelConfig, Provider, ProviderError, Usage

CONFIG_PATH = Path(__file__).parent.parent / "config.toml"


class Reply[T: BaseModel](BaseModel):
    """`output` is None when the request failed; `error` then says why."""

    output: T | None
    error: str | None
    model: str
    usage: Usage
    cost: float
    latency: float


def load_config(role: str, profile: str | None = None, path: Path = CONFIG_PATH) -> ModelConfig:
    """The given model profile, or the one config.toml assigns to this role."""
    config = tomllib.loads(path.read_text())
    name = profile or config["roles"][role]
    if name not in config["models"]:
        known = ", ".join(config["models"])
        raise ProviderError(f"unknown model profile {name!r}, expected one of: {known}", fatal=True)
    return ModelConfig.model_validate({**config["models"][name], "name": name})


def ask[T: BaseModel](provider: Provider, system: str, user: str, schema: type[T]) -> Reply[T]:
    start = time.monotonic()
    output, model, usage = None, provider.config.model, Usage()
    try:
        completion = provider.complete(system, user, schema)
    except ProviderError as e:
        if e.fatal:
            raise
        error = str(e)  # after the SDK's own retries; don't lose a paid eval run
    else:
        error, model, usage = completion.error, completion.model, completion.usage
        if error is None:
            try:
                output = schema.model_validate_json(completion.text)
            except ValidationError as e:
                error = f"invalid output: {e.error_count()} validation errors"
    return Reply[schema](
        output=output,
        error=error,
        model=model,
        usage=usage,
        cost=usage.cost(provider.config.prices),
        latency=time.monotonic() - start,
    )
