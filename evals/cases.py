"""Eval case schema and loader."""

from enum import StrEnum
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from assistant.corpus import Corpus
from assistant.schema import AnswerType

CASES_PATH = Path(__file__).parent / "cases.yaml"


class Status(StrEnum):
    draft = "draft"
    approved = "approved"
    needs_review = "needs_review"


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    question: str
    answer_type: AnswerType
    also_accept: list[AnswerType] = []  # other types that are defensible for this question
    required_sources: list[str] = []
    related_sources: list[str] = []
    trap_sources: list[str] = []
    must_say: list[str] = []
    must_not_say: list[str] = []
    status: Status = Status.draft
    reviewed_by: str | None = None
    notes: str = ""

    @property
    def accepted_types(self) -> list[AnswerType]:
        return [self.answer_type, *self.also_accept]


class CaseSet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    regulations_version: str
    handbook_version: str
    cases: list[Case]


def load_cases(path: Path = CASES_PATH) -> CaseSet:
    return CaseSet.model_validate(yaml.safe_load(path.read_text()))


def problems(case_set: CaseSet, corpus: Corpus) -> list[str]:
    """Everything that makes the cases stale or inconsistent with the ingested documents."""
    found = []
    if case_set.regulations_version != corpus.regulations.version:
        found.append(
            f"cases target Regulations {case_set.regulations_version!r}, "
            f"ingested {corpus.regulations.version!r}"
        )
    if case_set.handbook_version != corpus.handbook.version:
        found.append(
            f"cases target Handbook {case_set.handbook_version!r}, "
            f"ingested {corpus.handbook.version!r}"
        )
    for case in case_set.cases:
        sources = case.required_sources + case.related_sources + case.trap_sources
        found += [f"{case.id}: unknown source {s}" for s in sources if s not in corpus.texts]
        if set(case.trap_sources) & set(case.required_sources):
            found.append(f"{case.id}: a source is both required and a trap")
        if len(set(case.accepted_types)) != len(case.accepted_types):
            found.append(f"{case.id}: repeated answer type")
        if case.status == Status.approved and not case.reviewed_by:
            found.append(f"{case.id}: approved without reviewed_by")
    return found
