"""Тесты сборщика Википедии (полностью офлайн)."""

from __future__ import annotations

from collectors.wikipedia import WikipediaCollector
from models.article import Article
from tests.helpers import FakeResponse, FakeSession


def make_article(
    title: str,
    links: list[str] | None = None,
    categories: list[str] | None = None,
    qid: str | None = None,
    langlinks: dict | None = None,
) -> Article:
    return Article(
        title=title,
        language="ru",
        url=f"https://ru.wikipedia.org/wiki/{title}",
        text="",
        links=list(links or []),
        categories=list(categories or []),
        qid=qid,
        langlinks=dict(langlinks or {}),
    )


def test_links_are_collected_through_continue() -> None:
    """Ссылки не обрезаются на 50: три страницы continue склеиваются."""

    titles = [f"Link {index}" for index in range(120)]
    chunks = [titles[0:50], titles[50:100], titles[100:120]]
    responses = []

    for index, chunk in enumerate(chunks):
        payload = {
            "query": {
                "pages": [
                    {
                        "title": "Root",
                        "pageid": 1,
                        "extract": "text",
                        "links": [
                            {"ns": 0, "title": title} for title in chunk
                        ],
                        "categories": [{"title": "Категория:ИИ"}],
                        "langlinks": [{"lang": "en", "title": "Root EN"}],
                        "pageprops": {"wikibase_item": "Q1"},
                    }
                ]
            }
        }

        if index < len(chunks) - 1:
            payload["continue"] = {
                "plcontinue": f"token-{index}",
                "continue": "||",
            }

        responses.append(FakeResponse(payload))

    session = FakeSession(responses)
    collector = WikipediaCollector(delay=0, session=session)
    article = collector.get_article("Root")

    assert article is not None
    assert len(article.links) == 120
    assert len(session.calls) == 3
    assert article.qid == "Q1"
    assert article.langlinks == {"en": "Root EN"}
    assert article.categories == ["Категория:ИИ"]


def test_max_links_limits_requested_pages() -> None:
    session = FakeSession(
        [
            FakeResponse(
                {
                    "query": {
                        "pages": [
                            {
                                "title": "Root",
                                "links": [
                                    {"ns": 0, "title": f"L{index}"}
                                    for index in range(3)
                                ],
                            }
                        ]
                    },
                    "continue": {"plcontinue": "x", "continue": "||"},
                }
            )
        ]
    )

    collector = WikipediaCollector(delay=0, session=session, max_links=2)
    article = collector.get_article("Root")

    assert article is not None
    assert len(article.links) == 2
    assert collector.stats["links_truncated"] == 1


def test_collect_dedupes_after_redirect(monkeypatch) -> None:
    """Две ссылки на один редирект дают одну статью, а не две."""

    collector = WikipediaCollector(delay=0)

    monkeypatch.setattr(collector, "search_article", lambda query: "Root")
    monkeypatch.setattr(
        collector, "search_articles", lambda query, limit=50, offset=0: []
    )

    pages = {
        "Root": make_article("Root", links=["Alias One", "Alias Two"]),
        "Alias One": make_article("Canonical", links=["Leaf"]),
        "Alias Two": make_article("Canonical"),
        "Leaf": make_article("Leaf"),
    }

    monkeypatch.setattr(
        collector, "get_article", lambda title: pages.get(title)
    )

    result = collector.collect_articles("q", max_articles=5)

    assert [article.title for article in result] == [
        "Root",
        "Canonical",
        "Leaf",
    ]
    assert collector.stats["duplicates"] == 1


def test_collect_uses_search_seeds(monkeypatch) -> None:
    """Если BFS не даёт статей, добор идёт из результатов поиска."""

    collector = WikipediaCollector(delay=0)

    monkeypatch.setattr(collector, "search_article", lambda query: "Root")
    monkeypatch.setattr(
        collector,
        "search_articles",
        lambda query, limit=50, offset=0: ["Root", "Seed One", "Seed Two"],
    )

    pages = {
        "Root": make_article("Root"),
        "Seed One": make_article("Seed One"),
        "Seed Two": make_article("Seed Two"),
    }

    monkeypatch.setattr(
        collector, "get_article", lambda title: pages.get(title)
    )

    result = collector.collect_articles("q", max_articles=3)

    assert [article.title for article in result] == [
        "Root",
        "Seed One",
        "Seed Two",
    ]


def test_soft_relevance_defers_offtopic(monkeypatch) -> None:
    collector = WikipediaCollector(delay=0, relevance="soft")

    monkeypatch.setattr(collector, "search_article", lambda query: "Root")
    monkeypatch.setattr(
        collector, "search_articles", lambda query, limit=50, offset=0: []
    )

    pages = {
        "Root": make_article(
            "Root",
            links=["Offtopic", "Relevant One", "Relevant Two"],
            categories=["Категория:Искусственный интеллект"],
        ),
        "Offtopic": make_article(
            "Offtopic", categories=["Категория:Кино"]
        ),
        "Relevant One": make_article(
            "Relevant One",
            categories=["Категория:Искусственный интеллект"],
        ),
        "Relevant Two": make_article(
            "Relevant Two",
            categories=["Категория:Искусственный интеллект"],
        ),
    }

    monkeypatch.setattr(
        collector, "get_article", lambda title: pages.get(title)
    )

    result = collector.collect_articles("q", max_articles=3)

    assert [article.title for article in result] == [
        "Root",
        "Relevant One",
        "Relevant Two",
    ]
    assert collector.stats["deferred"] == 1


def test_collects_exactly_30_unique_articles(monkeypatch) -> None:
    """Требование задания: минимум 30 уникальных статей."""

    collector = WikipediaCollector(delay=0)
    titles = [f"Article {index}" for index in range(35)]

    monkeypatch.setattr(collector, "search_article", lambda query: titles[0])
    monkeypatch.setattr(
        collector,
        "search_articles",
        lambda query, limit=50, offset=0: titles if offset == 0 else [],
    )

    pages = {title: make_article(title) for title in titles}

    monkeypatch.setattr(
        collector, "get_article", lambda title: pages.get(title)
    )

    result = collector.collect_articles("q", max_articles=30)

    assert len(result) == 30
    assert len({article.title for article in result}) == 30


def test_relevance_check() -> None:
    collector = WikipediaCollector(delay=0, relevance="soft")
    roots = {"Категория:Искусственный интеллект"}

    assert collector._is_relevant(
        make_article("X", categories=["Категория:Кино"]), roots
    ) is False
    assert collector._is_relevant(
        make_article("Y", categories=["Категория:Искусственный интеллект"]),
        roots,
    ) is True

    off = WikipediaCollector(delay=0, relevance="off")
    assert off._is_relevant(
        make_article("Z", categories=["Категория:Кино"]), roots
    ) is True


def test_get_extract_returns_text() -> None:
    session = FakeSession(
        [
            FakeResponse(
                {
                    "query": {
                        "pages": [
                            {
                                "title": "Artificial intelligence",
                                "extract": "AI is a field of computer science.",
                            }
                        ]
                    }
                }
            )
        ]
    )

    collector = WikipediaCollector(language="en", delay=0, session=session)
    text = collector.get_extract("Artificial intelligence", max_chars=10)

    assert text == "AI is a fi"


def test_missing_article_returns_none() -> None:
    session = FakeSession(
        [
            FakeResponse(
                {"query": {"pages": [{"title": "Nope", "missing": True}]}}
            )
        ]
    )

    collector = WikipediaCollector(delay=0, session=session)

    assert collector.get_article("Nope") is None
