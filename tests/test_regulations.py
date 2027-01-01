import pytest

from ingest.regulations import SourceError, lexical_parent, parse_regulations

HEADER = """# <wca-title>WCA Regulations

<version>Version: January 1, 2000

## Notes
See [the site](https://example.org/).

"""


def article(body: str, number: str = "1") -> str:
    return f"## <article-{number}><x><x> Article {number}: Testing\n\n{body}\n"


def parse(body: str, number: str = "1"):
    return parse_regulations(
        HEADER + article(body, number), commit="abc", provisional=False, url="https://r/"
    )


def test_record_fields():
    doc = parse(
        "- 1a) Base rule.\n"
        "- 1a+1) [CLARIFICATION] See [Regulation 1a](regulations:regulation:1a), e.g. [x].\n"
    )
    record = doc.regulations[1]
    assert record.id == "1a+1"
    assert record.label == "CLARIFICATION"
    assert record.text == "See Regulation 1a, e.g. [x]."
    assert record.parent_id == "1a"
    assert record.cross_references == ["1a"]
    assert record.version == "January 1, 2000"
    assert record.url == "https://r/#1a+1"
    assert doc.notes.endswith("See the site.")


@pytest.mark.parametrize(
    ("reg_id", "parent"),
    [
        ("9f1", "9f"),
        ("9f12a", "9f12"),
        ("11e", None),
        ("A7c5", "A7c"),
        ("A7c", "A7"),
        ("A7", None),
        ("2c+", "2c"),
        ("11e++++", "11e"),
        ("11e+4", "11e"),
        ("A7c6+2", "A7c6"),
    ],
)
def test_parent(reg_id, parent):
    assert lexical_parent(reg_id) == parent


def test_both_plus_styles_are_kept_exactly():
    old = parse("- 1a) X.\n- 1a+) [ADDITION] Y.\n- 1a++) [ADDITION] Z.\n")
    new = parse("- 1a) X.\n- 1a+1) [ADDITION] Y.\n- 1a+12) [ADDITION] Z.\n")
    assert [r.id for r in old.regulations] == ["1a", "1a+", "1a++"]
    assert [r.id for r in new.regulations] == ["1a", "1a+1", "1a+12"]


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("- 1a) X.\n- 1a) Y.\n", "duplicate IDs"),
        ("- 1a1) X.\n", "missing parent 1a"),
        ("- 1a) X.\na stray continuation line\n", "neither an Article nor a Regulation"),
        ("- 1a) [Regulation 9z](regulations:regulation:9z)\n", "unknown cross-reference 9z"),
        ("- 2a) X.\n", "listed under Article 1"),
    ],
)
def test_rejects_broken_sources(body, message):
    with pytest.raises(SourceError, match=message):
        parse(body)


def test_known_orphan_has_no_parent():
    doc = parse("- 9q+1) [REMINDER] X.\n", number="9")
    assert doc.regulations[0].parent_id is None
