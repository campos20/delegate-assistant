"""The HTTP API. Questions and answers are never logged or stored."""

import json
import logging

import httpx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from api import auth
from api.auth import User
from api.limits import LimitReached, Limits
from api.settings import Settings
from assistant.corpus import HANDBOOK_PREFIX, NOTES_ID, Corpus
from assistant.model import ask
from assistant.prompt import build_system, build_user
from assistant.providers.base import Provider, ProviderError
from assistant.schema import Answer, AnswerType, check_citations

REGULATIONS_URL = "https://www.worldcubeassociation.org/regulations/"

log = logging.getLogger("api")
log.setLevel(logging.INFO)


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=2000, pattern=r"\S")


class Source(BaseModel):
    title: str
    quote: str
    url: str | None
    verified: bool  # the source exists and contains this exact quote


class Result(BaseModel):
    answer_type: AnswerType
    answer: str
    sources: list[Source]
    clarifying_question: str | None
    escalate_to: str | None
    regulations_version: str
    handbook_version: str


def describe(corpus: Corpus, source_id: str) -> tuple[str, str | None]:
    """Title and link of a source that exists."""
    if source_id == NOTES_ID:
        return "Regulations, introductory notes", REGULATIONS_URL
    if source_id.startswith(HANDBOOK_PREFIX):
        slug = source_id.removeprefix(HANDBOOK_PREFIX)
        section = next(s for s in corpus.handbook.sections if s.slug == slug)
        return f"Delegate Handbook, {section.title} (page {section.page})", section.url
    regulation = next(r for r in corpus.regulations.regulations if r.id == source_id)
    kind = "Guideline" if "+" in source_id else "Regulation"
    return f"{kind} {source_id}", regulation.url


def build_result(answer: Answer, corpus: Corpus) -> Result:
    sources = []
    for citation, check in zip(answer.citations, check_citations(answer, corpus), strict=True):
        title, url = citation.source_id, None
        if check.resolved_id:
            title, url = describe(corpus, check.resolved_id)
        sources.append(Source(title=title, quote=citation.quote, url=url, verified=check.valid))
    return Result(
        answer_type=answer.answer_type,
        answer=answer.answer,
        sources=sources,
        clarifying_question=answer.clarifying_question,
        escalate_to=answer.escalate_to,
        regulations_version=corpus.regulations.version,
        handbook_version=corpus.handbook.version,
    )


def create_app(
    settings: Settings, corpus: Corpus, provider: Provider, limits: Limits, http: httpx.Client
) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.http = http
    app.include_router(auth.router, prefix="/api")
    system = build_system(corpus)

    @app.middleware("http")
    async def no_store(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/questions")
    def question(body: Question, user: User) -> Result:
        try:
            month = limits.reserve(user)
        except LimitReached as e:
            raise HTTPException(429, f"{e.reason}_limit") from e
        try:
            reply = ask(provider, system, build_user(body.question), Answer)
        except ProviderError as e:  # a bad key or model name: nothing was billed
            limits.settle(month, 0)
            log.error("provider: %s", e)
            raise HTTPException(503, "unavailable") from e
        # A request that timed out may still be billed, so its reservation stays.
        timed_out = reply.cost == 0 and reply.latency >= provider.config.timeout
        if not timed_out:
            limits.settle(month, reply.cost)
        output = reply.output
        result = build_result(output, corpus) if output else None
        log.info(
            json.dumps(
                {
                    "model": reply.model,
                    "error": reply.error,
                    "type": output and output.answer_type,
                    "sources": result and len(result.sources),
                    "unverified": result and sum(not s.verified for s in result.sources),
                    "cost": round(reply.cost, 4),
                    "cache_read": reply.usage.cache_read,
                    "latency": round(reply.latency, 1),
                }
            )
        )
        if result is None:
            raise HTTPException(504 if timed_out else 502, "no_answer")
        return result

    return app
