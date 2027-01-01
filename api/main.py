"""Entry point, for Lambda (`api.main.handler`) and for uvicorn (`api.main:app`)."""

import httpx
from mangum import Mangum

from api.app import create_app
from api.limits import create_limits
from api.settings import load_settings
from assistant.corpus import Corpus
from assistant.model import load_config
from assistant.providers import create_provider

# API Gateway gives up after 30 seconds. A retry wouldn't fit, and the user can ask again.
MODEL_TIMEOUT = 25

settings = load_settings()
config = load_config("assistant").model_copy(update={"timeout": MODEL_TIMEOUT, "max_retries": 0})
app = create_app(
    settings,
    Corpus.load(),
    create_provider(config),
    create_limits(settings.table, settings.monthly_budget_usd, settings.user_daily_questions),
    httpx.Client(timeout=8),
)
handler = Mangum(app, lifespan="off")
