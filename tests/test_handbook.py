import pytest

from ingest.handbook import clean, lost_words, parse_handbook
from ingest.regulations import SourceError

SOURCE = """# Guide

Intro with a [link](#incidents).

# Table of Contents {.page-break-before}

- [Incidents](#incidents)

# Incidents

See [Regulation A7c+1](https://www.worldcubeassociation.org/regulations/#A7c+1).

<!-- hidden -->
# Report

### Incidents

Text.
"""
OUTLINE = [("Guide", 1), ("Table of Contents", 2), ("Incidents", 3), ("Report", 4)]
OUTLINE.append(("Incidents", 5))


def parse(source=SOURCE, outline=OUTLINE):
    return parse_handbook(source, outline, version="v", commit="c", url="https://h.pdf")


def test_sections():
    sections = parse().sections
    assert [s.slug for s in sections] == ["guide", "incidents", "report", "incidents-1"]
    assert [s.page for s in sections] == [1, 3, 4, 5]
    assert [s.parent_slug for s in sections] == [None, None, None, "report"]
    assert sections[1].regulation_references == ["A7c+1"]
    assert sections[1].url == "https://h.pdf#page=3"
    assert "hidden" not in sections[1].text


def test_outline_mismatch_is_an_error():
    with pytest.raises(SourceError, match="Report"):
        parse(outline=[entry for entry in OUTLINE if entry[0] != "Report"])


def test_broken_internal_link_is_an_error():
    with pytest.raises(SourceError, match="nowhere"):
        parse(SOURCE.replace("(#incidents)", "(#nowhere)"))


def test_clean_keeps_tables_and_drops_markup():
    html = "<table>\n  <tr>\n    <td>**Issue**</td>\n    <td>One.</br></br>\n    Two.</td>\n  </tr>"
    assert clean(html) == "Issue | One. Two."
    assert clean("_Note_: `a_b` and snake_case_name") == "Note: a_b and snake_case_name"
    assert clean("![](images/tree.png){.centered width=90%}") == (
        "[Image not included: images/tree.png]"
    )


def test_lost_words():
    pages = ["Guide Intro with a link. Extra Delegate Handbook Last update: 2000-01-01\n1"]
    assert dict(lost_words(parse(), pages)) == {"extra": 1}
