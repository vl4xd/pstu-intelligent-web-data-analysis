"""Нормализация текстовых полей.

Важно: читаемые поля (title, summary, description) НЕ приводятся к нижнему
регистру — иначе «ПНИПУ» превращается в «пнипу» и текст теряет читаемость.
Нижний регистр применяется только к служебному полю search_text, которое
используется для поиска и фильтрации по ключевым словам.
"""

from __future__ import annotations

import re

import ftfy

_PUNCTUATION_RE = re.compile(r"[\W_]+", re.UNICODE)


def clean_text(value):
    """Исправляет кодировку и нормализует пробелы, сохраняя регистр."""
    if not isinstance(value, str):
        return value

    value = ftfy.fix_text(value)
    value = " ".join(value.split())

    return value.strip()


def normalize_key(value: str) -> str:
    """Ключ для сравнения записей: регистр, ё→е, пунктуация и пробелы."""
    if not isinstance(value, str):
        return ""

    value = clean_text(value).casefold().replace("ё", "е")
    value = _PUNCTUATION_RE.sub(" ", value)

    return " ".join(value.split())


def build_search_text(*parts: str) -> str:
    """Служебное поле для поиска: только здесь текст приводится к нижнему регистру."""
    chunks = [
        clean_text(part).casefold()
        for part in parts
        if isinstance(part, str) and part.strip()
    ]

    return " ".join(chunks)
