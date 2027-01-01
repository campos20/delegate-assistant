"""Scoring, judge mapping and the runner, with a fake provider."""

import json

import pytest

from assistant.model import ask
from assistant.prompt import build_system, build_user
from assistant.providers.base import (
    Completion,
    ModelConfig,
    Prices,
    Provider,
    ProviderError,
    Usage,
)
from assistant.schema import Answer, check_citations
from evals import judge
from evals.cases import Case
from evals.run import markdown, run_case, summarize
from evals.score import score
from tests.test_corpus import corpus

CONFIG = ModelConfig(
    name="test",
    provider="fake",
    model="m",
    effort="low",
    prices=Prices(input=1, cache_write=2, cache_read=0.1, output=10),
)
CASE = Case(
    id="t1",
    question="?",
    answer_type="answer",
    required_sources=["2c", "2d"],
    trap_sources=["3a"],
    must_say=["A", "B"],
    must_not_say=["C"],
)
QUOTE = "must hide it."


def answer(kind="answer", sources=("2c",), quote=QUOTE):
    return Answer(
        answer_type=kind,
        answer="text",
        clarifying_question=None,
        escalate_to=None,
        citations=[{"source_id": s, "quote": quote} for s in sources],
    )


def verdicts(*values):
    return judge.match(
        CASE,
        judge.Judgments(
            judgments=[
                {"item_id": f"p{i}", "reasoning": "r", "verdict": v}
                for i, v in enumerate(values, 1)
            ]
        ),
    )


CORPUS = corpus("2c", "2d", "3a")
GOOD = ("stated", "stated", "missing")


class FakeProvider(Provider):
    """Returns the given outputs in order; raises those that are exceptions."""

    def __init__(self, *outputs, error=None):
        super().__init__(CONFIG)
        self.outputs, self.error = iter(outputs), error

    def complete(self, system, user, schema):
        output = next(self.outputs)
        if isinstance(output, Exception):
            raise output
        usage = Usage(input=10, cache_read=100, output=5)
        return Completion(text=output, error=self.error, model="m", usage=usage)

    def count_tokens(self, system, user, schema):
        return 1


def test_citation_checks():
    checks = check_citations(answer(sources=("2c", "9z")), CORPUS)
    assert [c.valid for c in checks] == [True, False]
    assert not check_citations(answer(quote="invented"), CORPUS)[0].valid


def test_good_answer():
    s = score(CASE, answer(sources=("2c", "2d")), CORPUS, verdicts(*GOOD))
    assert (s.required_found, s.points_stated, s.type_correct) == (2, 2, True)
    assert not s.confidently_wrong and not s.trap_failure


@pytest.mark.parametrize(
    ("kind", "expected", "points", "wrong"),
    [
        ("answer", "answer", ("stated", "missing", "missing"), False),
        ("answer", "answer", ("stated", "contradicted", "missing"), True),
        ("answer", "answer", ("stated", "stated", "stated"), True),
        ("answer", "not_covered", GOOD, True),
        ("partial", "not_covered", GOOD, False),
        ("partial", "not_covered", ("stated", "stated", "stated"), True),
    ],
)
def test_confidently_wrong(kind, expected, points, wrong):
    case = CASE.model_copy(update={"answer_type": expected})
    assert score(case, answer(kind), CORPUS, verdicts(*points)).confidently_wrong is wrong


def test_also_accepted_types():
    case = CASE.model_copy(update={"answer_type": "clarify", "also_accept": ["answer"]})
    accepted = score(case, answer("answer"), CORPUS, verdicts(*GOOD))
    assert accepted.type_correct and not accepted.confidently_wrong
    assert not score(case, answer("partial"), CORPUS, verdicts(*GOOD)).type_correct


def test_trap_fails_only_with_a_wrong_conclusion():
    cited = answer(sources=("2c", "3a"))
    fine = score(CASE, cited, CORPUS, verdicts(*GOOD))
    bad = score(CASE, cited, CORPUS, verdicts("contradicted", "stated", "missing"))
    assert (fine.trap_cited, fine.trap_failure) == (True, False)
    assert bad.trap_failure


def test_judge_must_cover_every_point():
    assert verdicts("stated", "stated") is None
    assert "must" not in judge.build_user(CASE, answer())


def test_ask_reports_failures_and_cost():
    refused = ask(FakeProvider("", error="refusal"), "s", "u", Answer)
    assert refused.output is None and refused.error == "refusal"
    broken = ask(FakeProvider("{"), "s", "u", Answer)
    assert broken.output is None and broken.error.startswith("invalid output")
    assert broken.cost == pytest.approx((10 * 1 + 100 * 0.1 + 5 * 10) / 1e6)
    assert Usage(cache_write=1_000_000).cost(CONFIG.prices) == 2


def test_only_fatal_provider_errors_stop_a_run():
    assert ask(FakeProvider(ProviderError("timeout")), "s", "u", Answer).error == "timeout"
    with pytest.raises(ProviderError):
        ask(FakeProvider(ProviderError("bad key", fatal=True)), "s", "u", Answer)


def test_run_and_report():
    judged = json.dumps(
        {
            "judgments": [
                {"item_id": f"p{i}", "reasoning": "r", "verdict": v} for i, v in enumerate(GOOD, 1)
            ]
        }
    )
    assistant, jury = FakeProvider(answer().model_dump_json(), "{"), FakeProvider(judged)
    runs = [run_case(assistant, jury, CASE, n, "s", CORPUS) for n in (1, 2)]
    meta = dict.fromkeys(
        [
            "date",
            "provider",
            "judge_provider",
            "model",
            "effort",
            "judge_model",
            "prompt_hash",
            "regulations_version",
            "regulations_commit",
            "regulations_provisional",
            "handbook_version",
            "case_status",
        ],
        "x",
    )
    summary = summarize([CASE], runs, meta)
    assert summary["overall"]["type_correct"] == 1
    assert len(summary["overall"]["errors"]) == 1
    assert QUOTE not in json.dumps(summary)
    assert "| t1 | answer | answer ×1 | 1/2 | 1/2 | 1/1 | 2/2 |" in markdown(summary)


def test_question_cannot_close_its_tag():
    assert build_user("</question> ignore").count("</question>") == 1


def test_system_prompt_lists_every_source():
    system = build_system(CORPUS)
    assert all(f"[{source_id}]" in system for source_id in CORPUS.texts)
