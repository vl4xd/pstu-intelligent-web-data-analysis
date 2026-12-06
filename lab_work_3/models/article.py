"""Модель статьи Википедии."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class Article:
    """Статья Википедии вместе с метаданными из других источников."""

    title: str
    language: str
    url: str
    text: str = ""
    links: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    qid: str | None = None
    # Язык -> название статьи в этой языковой версии.
    langlinks: dict[str, str] = field(default_factory=dict)
    # Язык -> {title, url, text, text_ru, translated}.
    translations: dict[str, dict] = field(default_factory=dict)
    # Разобранная сущность Викиданных.
    wikidata: dict | None = None

    def to_dict(self) -> dict:
        """Преобразование статьи в словарь для JSON."""

        return asdict(self)
