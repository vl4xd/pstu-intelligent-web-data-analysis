"""Тесты CLI и кодов возврата."""

from __future__ import annotations

from pathlib import Path

import main as main_module
from config import EXIT_FATAL, EXIT_OK, EXIT_PARTIAL, OutputPaths
from graph import GraphStats
from models.article import Article


def test_show_is_a_flag() -> None:
    parser = main_module.build_parser()

    assert parser.parse_args(["запрос"]).show is False
    assert parser.parse_args(["запрос", "--show"]).show is True


def test_output_paths_are_derived() -> None:
    paths = OutputPaths.from_output("custom/result.json")

    assert paths.dataset == Path("custom/result.json")
    assert paths.root == Path("custom")
    assert paths.graph_html == Path("custom/graph.html")
    assert paths.graph_dot == Path("custom/graph.dot")
    assert paths.cache_dir == Path("custom/.cache")


def test_output_can_be_a_directory() -> None:
    paths = OutputPaths.from_output("results")

    assert paths.dataset == Path("results/wikimedia.json")


def test_translate_languages_parsing() -> None:
    assert main_module.parse_translate_languages("en, de ,fr") == (
        "en",
        "de",
        "fr",
    )
    assert main_module.parse_translate_languages("") == ("en", "de", "fr")


def _fake_wikipedia(articles: list[Article]):
    class FakeWikipedia:
        def __init__(self, **kwargs):
            pass

        def collect_articles(self, query, max_articles, seed_limit):
            return list(articles)

    return FakeWikipedia


class FakeCommons:
    def __init__(self, **kwargs):
        pass

    def collect_for_articles(self, articles, images_per_article=3):
        return []


def _install_fakes(monkeypatch, articles: list[Article], saved: dict) -> None:
    def fake_build_graph(articles_arg, base_dir):
        return (
            GraphStats(
                nodes=len(articles_arg), edges=0, required=1
            ),
            {
                "nodes": [article.title for article in articles_arg],
                "edges": [],
            },
        )

    monkeypatch.setattr(
        main_module, "WikipediaCollector", _fake_wikipedia(articles)
    )
    monkeypatch.setattr(main_module, "CommonsCollector", FakeCommons)
    monkeypatch.setattr(main_module, "build_graph", fake_build_graph)
    monkeypatch.setattr(
        main_module,
        "save_dataset",
        lambda dataset, path: saved.update(dataset),
    )


def test_success_exit_code(monkeypatch, tmp_path) -> None:
    saved: dict = {}
    articles = [
        Article(title="A", language="ru", url="u", links=[])
    ]

    _install_fakes(monkeypatch, articles, saved)

    code = main_module.main(
        [
            "q",
            "--limit",
            "1",
            "--no-translate",
            "--no-wikidata",
            "--no-wiktionary",
            "--output",
            str(tmp_path / "out.json"),
        ]
    )

    assert code == EXIT_OK
    assert saved["metadata"]["query"] == "q"


def test_partial_exit_code_when_short(monkeypatch, tmp_path) -> None:
    saved: dict = {}
    articles = [
        Article(title="A", language="ru", url="u", links=[])
    ]

    _install_fakes(monkeypatch, articles, saved)

    code = main_module.main(
        [
            "q",
            "--limit",
            "5",
            "--no-translate",
            "--no-wikidata",
            "--no-wiktionary",
            "--output",
            str(tmp_path / "out.json"),
        ]
    )

    assert code == EXIT_PARTIAL


def test_fatal_exit_code_without_articles(monkeypatch, tmp_path) -> None:
    saved: dict = {}
    _install_fakes(monkeypatch, [], saved)

    code = main_module.main(
        [
            "q",
            "--no-translate",
            "--no-wikidata",
            "--no-wiktionary",
            "--output",
            str(tmp_path / "out.json"),
        ]
    )

    assert code == EXIT_FATAL
    assert saved == {}
