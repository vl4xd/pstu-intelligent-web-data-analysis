"""Модель сущности Викиданных."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class WikidataEntity:
    """Разобранная сущность Викиданных (Q-идентификатор)."""

    qid: str
    label: str = ""
    description: str = ""
    aliases: list[str] = field(default_factory=list)
    instance_of: list[str] = field(default_factory=list)
    claims: dict = field(default_factory=dict)
    sitelinks_count: int = 0
    url: str = ""

    def to_dict(self) -> dict:
        return asdict(self)
