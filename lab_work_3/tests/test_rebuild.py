"""Тесты пересборки графа из сохранённого wikimedia.json."""

from __future__ import annotations

import rebuild
from models.article import Article
from storage import build_dataset, save_dataset


def make_dataset() -> dict:
    articles = [
        Article(title="A", language="ru", url="u", links=["B"]),
        Article(title="B", language="ru", url="u", links=[]),
    ]

    return build_dataset(
        query="q",
        language="ru",
        requested_limit=2,
        articles=articles,
        images=[],
        graphs={"nodes": ["A", "B"], "edges": [["A", "B"]]},
        wikidata={},
        wiktionary=[],
    )


def test_rebuild_restores_graph_files(tmp_path) -> None:
    path = tmp_path / "wikimedia.json"
    save_dataset(make_dataset(), path)

    code = rebuild.main([str(path)])

    assert code == 0
    assert (tmp_path / "graph.dot").exists()
    assert (tmp_path / "graph.html").exists()

    dot = (tmp_path / "graph.dot").read_text(encoding="utf-8")

    assert '"A" -> "B";' in dot


def test_rebuild_missing_file_returns_error(tmp_path) -> None:
    assert rebuild.main([str(tmp_path / "nope.json")]) == 1
