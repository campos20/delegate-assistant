"""Checks on the real documents. Skipped in CI, which doesn't download them."""

import json
import re
from collections import Counter

import pytest

from ingest.__main__ import DATA
from ingest.models import Handbook, Regulations

pytestmark = pytest.mark.skipif(
    not (DATA / "handbook.json").exists(), reason="run `uv run python -m ingest` first"
)


@pytest.fixture(scope="module")
def regulations():
    return Regulations.model_validate(json.loads((DATA / "regulations.json").read_text()))


@pytest.fixture(scope="module")
def handbook():
    return Handbook.model_validate(json.loads((DATA / "handbook.json").read_text()))


def test_every_regulation_line_survives(regulations):
    """Counts bullets and words without using the parser's own regular expressions."""
    raw = (DATA / "raw" / "regulations.md").read_text()
    body = raw[raw.index("## <article-1>") :]
    bullets = [line.strip() for line in body.splitlines() if line.strip().startswith("- ")]
    assert [b[2 : b.index(")")] for b in bullets] == [r.id for r in regulations.regulations]

    def words(text):
        return Counter(re.findall(r"\w+", text))

    source = words(re.sub(r"\]\([^)]*\)", "]", "\n".join(bullets)))
    parsed = words("\n".join(f"{r.id} {r.label or ''} {r.text}" for r in regulations.regulations))
    assert source == parsed


def test_handbook_regulation_references_exist(regulations, handbook):
    known = {r.id for r in regulations.regulations}
    unknown = {i for s in handbook.sections for i in s.regulation_references} - known
    assert not unknown


def test_handbook_has_no_leftover_markup(handbook):
    for section in handbook.sections:
        assert not re.search(r"</?(td|tr|table|br)|\]\(|\*\*|:::|\{\.", section.text), section.slug
