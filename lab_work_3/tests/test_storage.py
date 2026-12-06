"""Тесты единого JSON-хранилища."""

from __future__ import annotations

import pytest

from models.article import Article
from storage import (
    StorageError,
    build_dataset,
    load_dataset,
    save_dataset,
    validate_dataset,
)


def make_articles() -> list[Article]:
    return [
        Article(
            title="A",
            language="ru",
            url="https://ru.wikipedia.org/wiki/A",
            text="text",
            links=["B"],
        ),
        Article(
            title="B",
            language="ru",
            url="https://ru.wikipedia.org/wiki/B",
            text="text",
            links=[],
        ),
    ]


def make_dataset() -> dict:
    return build_dataset(
        query="q",
        language="ru",
        requested_limit=2,
        articles=make_articles(),
        images=[{"title": "File:X.jpg", "author": "Jane"}],
        graphs={"nodes": ["A", "B"], "edges": [["A", "B"]]},
        wikidata={"Q1": {"qid": "Q1"}},
        wiktionary=[{"term": "A", "found": True, "definitions": ["x"]}],
        warnings=[],
        timings={"total": 1.0},
        sources={"wikipedia": {"status": "ok", "count": 2}},
    )


def test_roundtrip(tmp_path) -> None:
    dataset = make_dataset()
    path = tmp_path / "wikimedia.json"

    save_dataset(dataset, path)
    loaded = load_dataset(path)

    assert loaded["metadata"]["query"] == "q"
    assert loaded["metadata"]["unique_articles"] == 2
    assert [article["title"] for article in loaded["articles"]] == ["A", "B"]
    assert loaded["graphs"]["edges"] == [["A", "B"]]
    assert loaded["wikidata"]["Q1"]["qid"] == "Q1"
    assert loaded["wiktionary"][0]["term"] == "A"


def test_duplicate_article_is_detected() -> None:
    dataset = make_dataset()
    dataset["articles"].append(dict(dataset["articles"][0]))

    errors = validate_dataset(dataset)

    assert any("Дубликаты" in error for error in errors)


def test_graph_must_match_articles() -> None:
    dataset = make_dataset()
    dataset["graphs"]["nodes"] = ["A"]

    errors = validate_dataset(dataset)

    assert any("не совпадают" in error for error in errors)


def test_self_loop_is_detected() -> None:
    dataset = make_dataset()
    dataset["graphs"]["edges"] = [["A", "A"]]

    errors = validate_dataset(dataset)

    assert any("Самопетля" in error for error in errors)


def test_invalid_dataset_is_not_saved(tmp_path) -> None:
    dataset = make_dataset()
    dataset["articles"] = []

    with pytest.raises(StorageError):
        save_dataset(dataset, tmp_path / "broken.json")


def test_missing_file_raises(tmp_path) -> None:
    with pytest.raises(StorageError):
        load_dataset(tmp_path / "nope.json")
