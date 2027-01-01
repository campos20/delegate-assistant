"""Lookup over the ingested documents: source IDs, aliases and exact-quote checks."""

import json
import re
from functools import cached_property
from pathlib import Path

from pydantic import BaseModel

from ingest.models import Handbook, Regulations

DATA = Path(__file__).parent.parent / "data"
HANDBOOK_PREFIX = "handbook:"
NOTES_ID = "regulations-notes"


def normalize(text: str) -> str:
    """Ignore only typography: whitespace and curly versus straight quotes."""
    text = text.translate(str.maketrans("“”‘’\u00a0", "\"\"'' "))
    return re.sub(r"\s+", " ", text).strip()


class Corpus(BaseModel):
    regulations: Regulations
    handbook: Handbook

    @classmethod
    def load(cls, data: Path = DATA) -> "Corpus":
        return cls(
            regulations=Regulations.model_validate(
                json.loads((data / "regulations.json").read_text())
            ),
            handbook=Handbook.model_validate(json.loads((data / "handbook.json").read_text())),
        )

    @cached_property
    def texts(self) -> dict[str, str]:
        """Source ID -> citable text. Handbook IDs are `handbook:<slug>`."""
        texts = {r.id: r.text for r in self.regulations.regulations}
        texts |= {HANDBOOK_PREFIX + s.slug: s.text for s in self.handbook.sections}
        texts[NOTES_ID] = self.regulations.notes
        return texts

    def resolve(self, source_id: str) -> str | None:
        """Exact ID, or the same ID in the other plus style (`2c++` and `2c+2`)."""
        if source_id in self.texts:
            return source_id
        if match := re.fullmatch(r"([0-9A-Za-z]+)(\++)", source_id):
            other = f"{match[1]}+{len(match[2])}"
        elif match := re.fullmatch(r"([0-9A-Za-z]+)\+([1-9]\d?)", source_id):
            other = match[1] + "+" * int(match[2])
        else:
            return None
        return other if other in self.texts else None

    def has_quote(self, source_id: str, quote: str) -> bool:
        needle = normalize(quote)
        return bool(needle) and needle in normalize(self.texts.get(source_id, ""))
