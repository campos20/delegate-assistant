from pydantic import BaseModel


class Regulation(BaseModel):
    id: str
    text: str  # plain text: label and link targets removed
    label: str | None
    parent_id: str | None  # None for top-level Regulations and for known orphans
    article: str
    cross_references: list[str]
    version: str
    url: str


class Regulations(BaseModel):
    version: str
    commit: str
    provisional: bool
    notes: str  # the unnumbered text before Article 1
    articles: dict[str, str]
    regulations: list[Regulation]


class Section(BaseModel):
    slug: str
    title: str
    level: int
    parent_slug: str | None
    page: int
    text: str
    regulation_references: list[str]
    version: str
    url: str


class Handbook(BaseModel):
    version: str
    commit: str
    sections: list[Section]
