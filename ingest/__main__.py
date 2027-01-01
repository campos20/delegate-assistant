"""Download the pinned sources and write data/regulations.json and data/handbook.json."""

import io
import re
import tomllib
import urllib.request
from pathlib import Path

from pypdf import PdfReader

from ingest.handbook import TOC_TITLE, lost_words, parse_handbook
from ingest.regulations import SourceError, parse_regulations

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"


def download(url: str, name: str) -> bytes:
    """Fetch a source and keep the raw file for the full-document tests."""
    request = urllib.request.Request(url, headers={"User-Agent": "delegate-assistant-ingest"})
    with urllib.request.urlopen(request, timeout=60) as response:
        content = response.read()
    (DATA / "raw" / name).write_bytes(content)
    return content


def raw_url(source: dict) -> str:
    return f"https://raw.githubusercontent.com/{source['repo']}/{source['commit']}/{source['path']}"


def read_outline(reader: PdfReader) -> list[tuple[str, int]]:
    def walk(items):
        for item in items:
            if isinstance(item, list):
                yield from walk(item)
            else:
                # pandoc adds non-breaking spaces after abbreviations.
                yield item.title.replace("\xa0", " "), reader.get_destination_page_number(item) + 1

    return list(walk(reader.outline))


def main() -> None:
    sources = tomllib.loads((Path(__file__).parent / "sources.toml").read_text())
    (DATA / "raw").mkdir(parents=True, exist_ok=True)

    src = sources["regulations"]
    regulations = parse_regulations(
        download(raw_url(src), "regulations.md").decode(),
        commit=src["commit"],
        provisional=src["provisional"],
        url=src["url"],
    )

    src = sources["handbook"]
    reader = PdfReader(io.BytesIO(download(src["url"], "handbook.pdf")))
    outline = read_outline(reader)
    handbook = parse_handbook(
        download(raw_url(src), "handbook.md").decode(),
        outline,
        version=f"{src['commit_date']}+{src['commit'][:7]}",
        commit=src["commit"],
        url=src["url"],
    )
    pages = [page.extract_text() for page in reader.pages]
    contents_page = dict(outline)[TOC_TITLE]
    first_page_after = next(page for _, page in outline if page > contents_page)
    body = pages[: contents_page - 1] + pages[first_page_after - 1 :]
    if lost := lost_words(handbook, body):
        raise SourceError(
            "words in the Handbook PDF are missing from the parsed text "
            f"(parser bug, or the live PDF is newer than the pinned commit): {dict(lost)}"
        )

    known = {r.id for r in regulations.regulations}
    unknown = sorted({i for s in handbook.sections for i in s.regulation_references} - known)

    (DATA / "regulations.json").write_text(regulations.model_dump_json(indent=1))
    (DATA / "handbook.json").write_text(handbook.model_dump_json(indent=1))

    flag = " (PROVISIONAL: not on `official` yet)" if regulations.provisional else ""
    print(f"Regulations {regulations.version}{flag}: {len(regulations.regulations)} records")
    print(f"Handbook {handbook.version}: {len(handbook.sections)} sections")
    images = sum(len(re.findall(r"\[Image not included", s.text)) for s in handbook.sections)
    print(f"Handbook images not ingested: {images}")
    print(f"Handbook references to unknown Regulations: {unknown or 'none'}")


if __name__ == "__main__":
    main()
