"""Тесты графа: число узлов, рёбра и согласованность DOT/HTML."""

from __future__ import annotations

import pytest

from graph import ArticleGraph, GraphError, build_graph
from models.article import Article


def make_articles(count: int = 30) -> list[Article]:
    articles = []

    for index in range(count):
        links = [f"Article {index + 1}"] if index < count - 1 else []
        articles.append(
            Article(
                title=f"Article {index}",
                language="ru",
                url=f"https://ru.wikipedia.org/wiki/Article_{index}",
                text="",
                links=links,
            )
        )

    return articles


def test_graph_has_30_nodes_and_matching_dot(tmp_path) -> None:
    articles = make_articles(30)

    stats, data = build_graph(articles, base_dir=tmp_path)

    assert stats.nodes == 30
    assert stats.edges == 29
    assert stats.meets_requirement is True
    assert data["nodes"] == [article.title for article in articles]
    assert len(data["edges"]) == 29

    dot = (tmp_path / "graph.dot").read_text(encoding="utf-8")
    node_lines = [
        line
        for line in dot.splitlines()
        if line.strip().startswith('"') and "->" not in line
    ]
    edge_lines = [line for line in dot.splitlines() if "->" in line]

    assert len(node_lines) == 30
    assert len(edge_lines) == 29

    html = (tmp_path / "graph.html").read_text(encoding="utf-8")

    for article in articles:
        assert article.title in html


def test_edges_skip_self_loops_and_unknown_nodes() -> None:
    articles = [
        Article(
            title="A",
            language="ru",
            url="u",
            links=["A", "Missing", "B"],
        ),
        Article(title="B", language="ru", url="u", links=[]),
    ]

    graph = ArticleGraph()
    graph.add_articles(articles)
    stats = graph.stats()

    assert stats.nodes == 2
    assert stats.edges == 1
    assert graph.as_dict()["edges"] == [["A", "B"]]


def test_graph_marks_isolated_nodes() -> None:
    articles = make_articles(5)
    articles[0].links = []
    articles[1].links = []

    graph = ArticleGraph()
    graph.add_articles(articles)

    assert len(graph.stats().isolated) >= 2


def test_empty_articles_raise() -> None:
    graph = ArticleGraph()

    with pytest.raises(GraphError):
        graph.add_articles([])


def test_dot_escapes_quotes(tmp_path) -> None:
    articles = [
        Article(
            title='He said "hi"',
            language="ru",
            url="u",
            links=[],
        )
    ]

    graph = ArticleGraph()
    graph.add_articles(articles)
    graph.save_dot(tmp_path / "graph.dot")

    dot = (tmp_path / "graph.dot").read_text(encoding="utf-8")

    assert '\\"hi\\"' in dot
