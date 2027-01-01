import pytest

from assistant.corpus import Corpus
from ingest.models import Handbook, Regulation, Regulations, Section


def corpus(*ids):
    records = [
        Regulation(
            id=i,
            text="The “cover” must\nhide it.",
            label=None,
            parent_id=None,
            article="2",
            cross_references=[],
            version="v",
            url="u",
        )
        for i in ids
    ]
    section = Section(
        slug="venue",
        title="Venue",
        level=1,
        parent_slug=None,
        page=1,
        text="Hall.",
        regulation_references=[],
        version="v",
        url="u",
    )
    return Corpus(
        regulations=Regulations(
            version="v",
            commit="c",
            provisional=False,
            notes="Notes.",
            articles={"2": "Testing"},
            regulations=records,
        ),
        handbook=Handbook(version="v", commit="c", sections=[section]),
    )


@pytest.mark.parametrize(
    ("known", "asked", "expected"),
    [
        ("2c+2", "2c+2", "2c+2"),
        ("2c+2", "2c++", "2c+2"),
        ("2c++", "2c+2", "2c++"),
        ("2c+2", "2c+", None),
        ("2c+2", "2C+2", None),
    ],
)
def test_resolve(known, asked, expected):
    assert corpus(known).resolve(asked) == expected


def test_quotes():
    c = corpus("2c")
    assert c.has_quote("2c", 'The "cover" must hide it.')
    assert not c.has_quote("2c", "The cover must hide it.")
    assert not c.has_quote("2c", " ")
    assert not c.has_quote("9z", "The")
    assert c.has_quote("handbook:venue", "Hall.")
