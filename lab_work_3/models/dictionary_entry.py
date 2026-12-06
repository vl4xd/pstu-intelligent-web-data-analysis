"""Модель словарной статьи Викисловаря."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class DictionaryEntry:
    """Определения термина из русского Викисловаря."""

    term: str
    url: str
    found: bool = False
    part_of_speech: str = ""
    definitions: list[str] = field(default_factory=list)
    language: str = "ru"

    def to_dict(self) -> dict:
        return asdict(self)
