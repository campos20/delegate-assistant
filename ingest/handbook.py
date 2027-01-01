"""Parse the Delegate Handbook from its Markdown source, one record per heading.

Page numbers come from the published PDF's outline. The PDF text is also compared with the
parsed text, which catches both parser losses and a PDF that no longer matches the source.
"""

import re
from collections import Counter

from ingest.models import Handbook, Section
from ingest.regulations import ID, SourceError

HEADING = re.compile(r"^(#{1,6}) +(.+?)(?: +\{[^}]*\})? *$")
TOC_TITLE = "Table of Contents"
REGULATION_LINK = re.compile(rf"worldcubeassociation\.org/regulations/#({ID})")


def slugify(title: str) -> str:
    """Same slugs as pandoc, so they match the Handbook's own internal links."""
    return re.sub(r"\s+", "-", re.sub(r"[^\w\s.-]", "", title.lower()).strip())


def clean(markdown: str) -> str:
    """Markdown/HTML to plain text, keeping every word a reader sees."""
    text = re.sub(r"<!--.*?-->", "", markdown, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\(([^)]*)\)(\{[^}]*\})?", r"[Image not included: \1]", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^:{3,}.*$", "", text, flags=re.M)
    text = re.sub(r"\{\.[^}]*\}", "", text)
    # HTML tables: one line per row, cells separated by " | ".
    text = re.sub(r"(?:</?br ?/?>\s*)+", " ", text)
    text = re.sub(r"</td>\s*<td>\s*", " | ", text)
    text = re.sub(r"\s*</?(?:table|tr|td)>[ \t]*", "\n", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"(?<![\w/])[_*](\S(?:[^_*\n]*\S)?)[_*](?!\w)", r"\1", text)
    text = re.sub(r"[ \t]+$", "", text.replace("`", ""), flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def parse_handbook(
    source: str, outline: list[tuple[str, int]], *, version: str, commit: str, url: str
) -> Handbook:
    """`outline` is the PDF's bookmarks in order: (title, 1-based page)."""
    chunks: list[tuple[int, str, list[str]]] = []
    for line in re.sub(r"<!--.*?-->", "", source, flags=re.S).splitlines():
        if heading := HEADING.match(line):
            chunks.append((len(heading[1]), clean(heading[2]), []))
        elif chunks:
            chunks[-1][2].append(line)
        elif line.strip():
            raise SourceError(f"text before the first heading: {line!r}")

    titles = [title for _, title, _ in chunks]
    if titles != [title for title, _ in outline]:
        difference = set(titles) ^ {title for title, _ in outline}
        raise SourceError(f"Markdown headings and PDF outline differ: {sorted(difference)}")

    sections: list[Section] = []
    seen: Counter[str] = Counter()
    ancestors: list[tuple[int, str]] = []
    for (level, title, lines), (_, page) in zip(chunks, outline, strict=True):
        base = slugify(title)
        slug = f"{base}-{seen[base]}" if seen[base] else base
        seen[base] += 1
        while ancestors and ancestors[-1][0] >= level:
            ancestors.pop()
        parent = ancestors[-1][1] if ancestors else None
        ancestors.append((level, slug))
        if title == TOC_TITLE:
            continue
        body = "\n".join(lines)
        sections.append(
            Section(
                slug=slug,
                title=title,
                level=level,
                parent_slug=parent,
                page=page,
                text=clean(body),
                regulation_references=list(dict.fromkeys(REGULATION_LINK.findall(body))),
                version=version,
                url=f"{url}#page={page}",
            )
        )

    slugs = [s.slug for s in sections]
    if len(slugs) != len(set(slugs)):
        raise SourceError("duplicate section slugs")
    broken = set(re.findall(r"\]\(#([^)]+)\)", source)) - set(slugs)
    if broken:
        raise SourceError(f"internal links without a section: {sorted(broken)}")
    return Handbook(version=version, commit=commit, sections=sections)


def words(text: str) -> Counter[str]:
    return Counter(re.findall(r"\w+", text.lower()))


def lost_words(handbook: Handbook, pdf_pages: list[str]) -> Counter[str]:
    """Words the PDF has more often than the parsed sections."""
    footer = re.compile(r"Delegate Handbook Last update: \S+\s+\d+\s*$")
    pdf = "\n".join(footer.sub("", page) for page in pdf_pages)
    parsed = "\n".join(f"{s.title}\n{s.text}" for s in handbook.sections)
    return words(pdf) - words(parsed)
