import pytest

from assistant.corpus import DATA, Corpus
from evals.cases import Status, load_cases, problems


def test_cases_load():
    cases = load_cases().cases
    assert len({c.id for c in cases}) == len(cases) == 10
    assert all(c.reviewed_by for c in cases if c.status == Status.approved)


@pytest.mark.skipif(not (DATA / "handbook.json").exists(), reason="documents not ingested")
def test_cases_match_the_ingested_documents():
    assert problems(load_cases(), Corpus.load()) == []
