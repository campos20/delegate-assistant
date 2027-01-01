"""Settings from the environment. On Lambda, secrets come from SSM Parameter Store."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    base_url: str  # public origin, without a trailing slash
    wca_client_id: str
    wca_client_secret: str
    session_secret: str
    table: str | None = None  # DynamoDB table; None keeps the limits in memory
    monthly_budget_usd: float = 10.0
    user_daily_questions: int = 20

    def __post_init__(self):
        if len(self.session_secret) < 32:
            raise ValueError("SESSION_SECRET must have at least 32 characters")

    @property
    def secure(self) -> bool:
        return self.base_url.startswith("https://")

    @property
    def redirect_uri(self) -> str:
        return f"{self.base_url}/api/callback"


def load_settings() -> Settings:
    if prefix := os.environ.get("PARAMETER_PREFIX"):
        load_parameters(prefix)
    env = os.environ
    return Settings(
        base_url=env["BASE_URL"].rstrip("/"),
        wca_client_id=env["WCA_CLIENT_ID"],
        wca_client_secret=env["WCA_CLIENT_SECRET"],
        session_secret=env["SESSION_SECRET"],
        table=env.get("TABLE"),
        monthly_budget_usd=float(env.get("MONTHLY_BUDGET_USD", "10")),
        user_daily_questions=int(env.get("USER_DAILY_QUESTIONS", "20")),
    )


def load_parameters(prefix: str) -> None:
    """Copy `<prefix>/NAME` parameters to the environment variables `NAME`."""
    import boto3

    pages = boto3.client("ssm").get_paginator("get_parameters_by_path")
    for page in pages.paginate(Path=prefix, WithDecryption=True):
        for parameter in page["Parameters"]:
            os.environ[parameter["Name"].rsplit("/", 1)[1]] = parameter["Value"]
