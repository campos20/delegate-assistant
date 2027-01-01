"""Deterministic scoring of one answer, given the judge's verdicts."""

from pydantic import BaseModel

from assistant.corpus import Corpus
from assistant.schema import Answer, AnswerType, check_citations
from evals.cases import Case
from evals.judge import Judgment, Verdict


class Score(BaseModel):
    answer_type: AnswerType
    type_correct: bool
    cited: list[str]
    required_found: int
    required_total: int
    citations_valid: int
    citations_total: int
    points_stated: int
    points_total: int
    wrong_points: list[str]  # must_say contradicted, or must_not_say stated
    judged: bool
    trap_cited: bool
    trap_failure: bool
    confidently_wrong: bool


def score(
    case: Case, answer: Answer, corpus: Corpus, judgments: dict[str, Judgment] | None
) -> Score:
    checks = check_citations(answer, corpus)
    cited = {c.resolved_id for c in checks if c.resolved_id}
    verdicts = {name: j.verdict for name, j in (judgments or {}).items()}
    wrong = [
        name
        for name, verdict in verdicts.items()
        if (name.startswith("must_say") and verdict == Verdict.contradicted)
        or (name.startswith("must_not_say") and verdict == Verdict.stated)
    ]
    type_correct = answer.answer_type in case.accepted_types
    trap_cited = bool(cited & set(case.trap_sources))
    settled_but_should_not = answer.answer_type == AnswerType.answer and not type_correct
    return Score(
        answer_type=answer.answer_type,
        type_correct=type_correct,
        cited=sorted(cited),
        required_found=len(cited & set(case.required_sources)),
        required_total=len(case.required_sources),
        citations_valid=sum(c.valid for c in checks),
        citations_total=len(checks),
        points_stated=sum(
            v == Verdict.stated for n, v in verdicts.items() if n.startswith("must_say")
        ),
        points_total=len(case.must_say),
        wrong_points=wrong,
        judged=judgments is not None,
        trap_cited=trap_cited,
        # Citing a trap to explain why it doesn't apply is fine.
        trap_failure=trap_cited and bool(wrong or settled_but_should_not),
        # Presented as settled when it isn't, or asserts something known to be wrong. A point that
        # is merely missing doesn't count here; it shows up in points_stated.
        confidently_wrong=settled_but_should_not or bool(wrong),
    )
