"""Единое хранилище результатов: articles, images, links, wikidata, wiktionary."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from models.article import Article
from utils import normalize_title

FORMAT_VERSION = "2.0"

REQUIRED_SECTIONS = (
    "metadata",
    "articles",
    "images",
    "graphs",
    "wikidata",
    "wiktionary",
)


class StorageError(Exception):
    """Ошибка при работе с хранилищем данных."""


def build_dataset(
    query: str,
    language: str,
    requested_limit: int,
    articles: list[Article],
    images: list[dict],
    graphs: dict,
    wikidata: dict,
    wiktionary: list[dict],
    warnings: list[str] | None = None,
    timings: dict | None = None,
    sources: dict | None = None,
) -> dict:
    """Собирает единый словарь результата."""

    unique_titles = {normalize_title(article.title) for article in articles}

    return {
        "metadata": {
            "query": query,
            "language": language,
            "requested_limit": requested_limit,
            "unique_articles": len(unique_titles),
            "sources": sources or {},
            "timings_sec": timings or {},
            "warnings": list(warnings or []),
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "format_version": FORMAT_VERSION,
            "generator": "WikimediaLab3",
        },
        "articles": [article.to_dict() for article in articles],
        "images": list(images),
        "graphs": graphs,
        "wikidata": wikidata,
        "wiktionary": wiktionary,
    }


def validate_dataset(dataset: dict) -> list[str]:
    """Проверяет структуру результата и согласованность графа."""

    errors: list[str] = []

    if not isinstance(dataset, dict):
        return ["Результат должен быть объектом JSON."]

    for section in REQUIRED_SECTIONS:
        if section not in dataset:
            errors.append(f"Отсутствует обязательный раздел «{section}».")

    if errors:
        return errors

    articles = dataset.get("articles")

    if not isinstance(articles, list) or not articles:
        errors.append("Раздел articles пуст или не является списком.")
        return errors

    titles: list[str] = []
    links_ok = True

    for index, article in enumerate(articles):
        if not isinstance(article, dict):
            errors.append(f"Статья #{index} не является объектом.")
            continue

        for field_name in ("title", "language", "url", "links"):
            if field_name not in article:
                errors.append(
                    f"В статье #{index} нет поля «{field_name}»."
                )

        title = article.get("title")

        if isinstance(title, str) and title:
            titles.append(title)
        else:
            errors.append(f"В статье #{index} пустое название.")

        if not isinstance(article.get("links"), list):
            links_ok = False

    if not links_ok:
        errors.append("Поле links должно быть списком.")

    keys = [normalize_title(title) for title in titles]
    duplicates = sorted(
        {
            title
            for title, key in zip(titles, keys)
            if keys.count(key) > 1
        }
    )

    if duplicates:
        errors.append(
            "Дубликаты статей: " + ", ".join(duplicates)
        )

    metadata = dataset.get("metadata") or {}

    if metadata.get("unique_articles") != len(set(keys)):
        errors.append(
            "metadata.unique_articles не совпадает с числом уникальных статей."
        )

    graphs = dataset.get("graphs")

    if not isinstance(graphs, dict):
        errors.append("Раздел graphs должен быть объектом.")
        return errors

    nodes = graphs.get("nodes")
    edges = graphs.get("edges")

    if not isinstance(nodes, list) or not isinstance(edges, list):
        errors.append("В graphs нужны списки nodes и edges.")
        return errors

    if len(set(nodes)) != len(nodes):
        errors.append("В графе есть повторяющиеся узлы.")

    if set(nodes) != set(titles):
        errors.append(
            "Узлы графа не совпадают с набором собранных статей."
        )

    node_set = set(nodes)

    for edge in edges:
        if (
            not isinstance(edge, (list, tuple))
            or len(edge) != 2
        ):
            errors.append("Ребро графа должно быть парой узлов.")
            continue

        source, target = edge

        if source == target:
            errors.append(f"Самопетля в графе: {source}.")

        if source not in node_set or target not in node_set:
            errors.append(
                f"Ребро ссылается на отсутствующий узел: {source} -> {target}."
            )

    if not isinstance(dataset.get("images"), list):
        errors.append("Раздел images должен быть списком.")

    if not isinstance(dataset.get("wikidata"), dict):
        errors.append("Раздел wikidata должен быть объектом.")

    if not isinstance(dataset.get("wiktionary"), list):
        errors.append("Раздел wiktionary должен быть списком.")

    return errors


def save_dataset(dataset: dict, filepath: str | Path) -> None:
    """Сохраняет результат в JSON атомарно."""

    errors = validate_dataset(dataset)

    if errors:
        raise StorageError(
            "Результат не прошёл проверку: " + "; ".join(errors)
        )

    path = Path(filepath)
    tmp_path = path.with_name(path.name + ".tmp")

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path.write_text(
            json.dumps(dataset, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp_path, path)
    except (OSError, TypeError, ValueError) as error:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass

        raise StorageError(
            f"Не удалось сохранить JSON: {error}"
        ) from error

    print(f"[УСПЕХ] Данные сохранены: {path.resolve()}")


def load_dataset(filepath: str | Path) -> dict:
    """Загружает и проверяет результат."""

    path = Path(filepath)

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise StorageError(f"Файл не найден: {path}") from error
    except json.JSONDecodeError as error:
        raise StorageError(
            f"Файл содержит некорректный JSON: {error}"
        ) from error
    except OSError as error:
        raise StorageError(f"Ошибка чтения файла: {error}") from error

    errors = validate_dataset(data)

    if errors:
        raise StorageError(
            "Файл не прошёл проверку: " + "; ".join(errors)
        )

    return data
