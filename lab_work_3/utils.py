"""Вспомогательные функции, общие для всех сборщиков."""

from __future__ import annotations

import hashlib
import html
import re

_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")


def strip_html(value) -> str:
    """Убирает HTML-теги и сущности из строки.

    Именно эта функция превращает сырое поле Artist из extmetadata
    (``<a href="//commons.wikimedia.org/...">Jebulon</a>``) в ``Jebulon``.
    """

    if value is None:
        return ""

    if not isinstance(value, str):
        value = str(value)

    text = _TAG_RE.sub(" ", value)
    text = html.unescape(text)
    text = text.replace("\xa0", " ")

    return _WHITESPACE_RE.sub(" ", text).strip()


def normalize_title(title: str) -> str:
    """Нормализует название статьи для сравнения и дедупликации."""

    if not title:
        return ""

    return _WHITESPACE_RE.sub(" ", str(title).replace("_", " ")).strip().casefold()


def chunk_text(text: str, size: int) -> list[str]:
    """Разбивает текст на куски не длиннее ``size`` символов."""

    if size <= 0:
        raise ValueError("Размер фрагмента должен быть положительным.")

    text = text or ""

    if len(text) <= size:
        return [text] if text else []

    chunks: list[str] = []
    start = 0

    while start < len(text):
        end = min(start + size, len(text))

        if end < len(text):
            cut = text.rfind(" ", start, end)

            if cut > start:
                end = cut

        piece = text[start:end].strip()

        if piece:
            chunks.append(piece)

        start = end

    return chunks


def sha1_text(text: str) -> str:
    """Устойчивый ключ кэша для произвольного текста."""

    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()


def iter_pages(query: dict) -> list[dict]:
    """Возвращает страницы ответа MediaWiki при любом formatversion."""

    pages = (query or {}).get("pages") or []

    if isinstance(pages, dict):
        return list(pages.values())

    return list(pages)


def first_page(query: dict) -> dict | None:
    """Первая страница ответа MediaWiki или None."""

    pages = iter_pages(query)

    return pages[0] if pages else None
