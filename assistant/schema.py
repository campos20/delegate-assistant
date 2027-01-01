"""The answer format, and the checks the model can't be trusted to do itself."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from assistant.corpus import Corpus


class AnswerType(StrEnum):
    answer = "answer"
    partial = "partial"
    judgment = "judgment"
    clarify = "clarify"
    not_covered = "not_covered"
    escalate = "escalate"


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(description="ID exactly as shown in the documents")
    quote: str = Field(description="Exact, contiguous quote from that source, in English")


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer_type: AnswerType
    answer: str = Field(description="Short answer in the language of the question")
    citations: list[Citation]
    clarifying_question: str | None
    escalate_to: str | None = Field(description="WCA team to contact, if one must be involved")


class CitationCheck(BaseModel):
    source_id: str
    resolved_id: str | None  # None: no such source
    quote_found: bool

    @property
    def valid(self) -> bool:
        return self.resolved_id is not None and self.quote_found


def check_citations(answer: Answer, corpus: Corpus) -> list[CitationCheck]:
    checks = []
    for citation in answer.citations:
        resolved = corpus.resolve(citation.source_id)
        found = resolved is not None and corpus.has_quote(resolved, citation.quote)
        checks.append(
            CitationCheck(source_id=citation.source_id, resolved_id=resolved, quote_found=found)
        )
    return checks
