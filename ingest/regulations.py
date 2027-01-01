"""Parse wca-regulations.md: one record per numbered Regulation."""

import re
from collections import Counter

from ingest.models import Regulation, Regulations

# Plus suffixes are `2c++` up to 2026 and `2c+2` from 2027. IDs are kept exactly as written.
ID = r"[0-9A-Z][0-9a-zA-Z]*(?:\+\d+|\++)?"
REGULATION_LINE = re.compile(rf"^ *- ({ID})\) (?:\[([A-Z]+)\] )?(.+?)\s*$")
ARTICLE_LINE = re.compile(r"^## <article-([0-9A-Z]+)>(?:<[^>]*>)* *Article \1: (.+?)\s*$")
VERSION_LINE = re.compile(r"^<version>Version: (.+?)\s*$", re.M)
LINK = re.compile(r"\[([^\]]*)\]\(([^)]*)\)")

# Additions whose base Regulation does not exist in the source (it was removed upstream).
KNOWN_ORPHANS = {"5c+", "9q+", "5c+1", "9q+1"}


class SourceError(ValueError):
    """The source does not have the structure the parser relies on."""


def plain(markdown: str) -> str:
    return LINK.sub(r"\1", markdown)


def lexical_parent(reg_id: str) -> str | None:
    """`A7c5+1` -> `A7c5` -> `A7c` -> `A7` -> None (`A` is an Article, not a Regulation)."""
    if "+" in reg_id:
        return reg_id[: reg_id.index("+")]
    parent = re.sub(r"(\d+|[a-z])$", "", reg_id)
    return None if re.fullmatch(r"\d+|[A-Z]|", parent) else parent


def parse_regulations(source: str, *, commit: str, provisional: bool, url: str) -> Regulations:
    version_match = VERSION_LINE.search(source)
    if not version_match:
        raise SourceError("no <version> line")
    version = version_match[1]

    articles: dict[str, str] = {}
    records: list[Regulation] = []
    notes: list[str] = []
    article = None
    for number, line in enumerate(source.splitlines(), 1):
        if heading := ARTICLE_LINE.match(line):
            article = heading[1]
            articles[article] = heading[2]
        elif article is None:
            notes.append(line)
        elif match := REGULATION_LINE.match(line):
            reg_id, label, body = match.groups()
            records.append(
                Regulation(
                    id=reg_id,
                    text=plain(body),
                    label=label,
                    parent_id=None if reg_id in KNOWN_ORPHANS else lexical_parent(reg_id),
                    article=article,
                    cross_references=list(
                        dict.fromkeys(re.findall(r"\(regulations:regulation:([^)]+)\)", body))
                    ),
                    version=version,
                    url=f"{url}#{reg_id}",
                )
            )
        elif line.strip():
            raise SourceError(f"line {number} is neither an Article nor a Regulation: {line!r}")

    result = Regulations(
        version=version,
        commit=commit,
        provisional=provisional,
        notes=_clean_notes("\n".join(notes)),
        articles=articles,
        regulations=records,
    )
    check_regulations(result)
    return result


def _clean_notes(text: str) -> str:
    text = re.sub(r"<[^>\n]+> ?", "", plain(text))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def check_regulations(doc: Regulations) -> None:
    problems = []
    ids = {r.id for r in doc.regulations}
    if not ids:
        problems.append("no Regulations found")
    duplicates = [i for i, n in Counter(r.id for r in doc.regulations).items() if n > 1]
    if duplicates:
        problems.append(f"duplicate IDs: {duplicates}")
    for r in doc.regulations:
        if r.parent_id and r.parent_id not in ids:
            problems.append(f"{r.id}: missing parent {r.parent_id}")
        if not r.id.startswith(r.article):
            problems.append(f"{r.id}: listed under Article {r.article}")
        for ref in r.cross_references:
            if ref not in ids:
                problems.append(f"{r.id}: unknown cross-reference {ref}")
    if problems:
        raise SourceError("; ".join(problems))
