"""What every provider adapter takes and returns. Nothing here depends on a vendor."""

import os
from abc import ABC, abstractmethod

from pydantic import BaseModel, ConfigDict


class ProviderError(Exception):
    """`fatal` means that retrying other questions can't help, e.g. a bad key or model name."""

    def __init__(self, message: str, *, fatal: bool = False):
        super().__init__(message)
        self.fatal = fatal


class Prices(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input: float
    cache_write: float
    cache_read: float
    output: float


class Usage(BaseModel):
    """Token counts that don't overlap: `input` excludes cached tokens."""

    input: int = 0
    cache_write: int = 0
    cache_read: int = 0
    output: int = 0

    def cost(self, prices: Prices) -> float:
        return sum(getattr(self, k) * getattr(prices, k) for k in Usage.model_fields) / 1_000_000


class ModelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    provider: str
    model: str
    effort: str
    max_tokens: int = 16000
    timeout: float = 600  # seconds; this and max_retries are the SDKs' own defaults
    max_retries: int = 2
    prices: Prices


class Completion(BaseModel):
    text: str
    error: str | None  # set when the response is not a complete answer, e.g. a refusal
    model: str
    usage: Usage


class Provider(ABC):
    """One JSON request to one model. `system` is the long part that should be cached."""

    def __init__(self, config: ModelConfig):
        self.config = config

    @abstractmethod
    def complete(self, system: str, user: str, schema: type[BaseModel]) -> Completion: ...

    @abstractmethod
    def count_tokens(self, system: str, user: str, schema: type[BaseModel]) -> int: ...


def api_key(variable: str) -> str:
    if key := os.environ.get(variable):
        return key
    raise ProviderError(f"set {variable} first", fatal=True)
