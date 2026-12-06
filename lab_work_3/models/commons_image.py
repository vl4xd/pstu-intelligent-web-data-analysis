"""Модель изображения Wikimedia Commons."""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass
class CommonsImage:
    """Изображение с автором и лицензией."""

    title: str
    article_title: str
    article_url: str
    image_url: str
    original_url: str
    file_page: str
    description: str
    author: str
    license: str
    mime: str = ""

    def to_dict(self) -> dict:
        return asdict(self)
