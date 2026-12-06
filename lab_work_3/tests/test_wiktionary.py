"""Тесты Викисловаря: разбор викитекста и поиск терминов."""

from __future__ import annotations

from collectors.wiktionary import WiktionaryCollector
from models.article import Article
from tests.helpers import FakeResponse, FakeSession

# Структура повторяет реальную статью «интеллект» в ru.wiktionary.
WIKITEXT = """{{wikipedia}}
= {{-ru-}} =

=== Морфологические и синтаксические свойства ===
{{сущ ru m ina 1a
|основа= интелле́кт
}}

=== Семантические свойства ===

==== Значение ====
# мыслительные [[способности]], [[ум]] {{пример|}}
#
# {{пример|Он проявил [[интеллект]].}}
## подзначение, которое не считается определением

==== Синонимы ====
# [[ум]], [[разум]], [[рассудок]]

==== Антонимы ====
# [[бездумье]]
"""


def test_parse_entry_extracts_only_meaning_section() -> None:
    collector = WiktionaryCollector(delay=0, session=FakeSession([]))
    entry = collector.parse_entry("интеллект", WIKITEXT)

    assert entry.found is True
    assert entry.definitions == ["мыслительные способности, ум"]
    assert "ум, разум, рассудок" not in entry.definitions
    assert entry.part_of_speech == "существительное"
    assert entry.url.startswith("https://ru.wiktionary.org/wiki/")


def test_parse_entry_without_definitions() -> None:
    collector = WiktionaryCollector(delay=0, session=FakeSession([]))
    entry = collector.parse_entry("пусто", "= {{-ru-}} =\n")

    assert entry.found is False
    assert entry.definitions == []


def test_lookup_uses_normalized_titles() -> None:
    session = FakeSession(
        [
            FakeResponse(
                {
                    "query": {
                        "pages": [
                            {
                                "title": "Интеллект",
                                "revisions": [
                                    {
                                        "slots": {
                                            "main": {"content": WIKITEXT}
                                        }
                                    }
                                ],
                            }
                        ],
                        "normalized": [
                            {"from": "интеллект", "to": "Интеллект"}
                        ],
                    }
                }
            )
        ]
    )

    collector = WiktionaryCollector(delay=0, session=session)
    entries = collector.lookup(["интеллект"])

    assert len(entries) == 1
    assert entries[0].term == "интеллект"
    assert entries[0].found is True


def test_lookup_falls_back_to_lowercase_title() -> None:
    """ru.wiktionary различает регистр: ищем и «Интеллект», и «интеллект»."""

    session = FakeSession(
        [
            FakeResponse(
                {
                    "query": {
                        "pages": [
                            {"title": "Интеллект", "missing": True},
                            {
                                "title": "интеллект",
                                "revisions": [
                                    {
                                        "slots": {
                                            "main": {"content": WIKITEXT}
                                        }
                                    }
                                ],
                            },
                        ]
                    }
                }
            )
        ]
    )

    collector = WiktionaryCollector(delay=0, session=session)
    entries = collector.lookup(["Интеллект"])

    assert len(entries) == 1
    assert entries[0].term == "Интеллект"
    assert entries[0].found is True
    assert len(session.calls) == 1


def test_collect_terms_adds_significant_words() -> None:
    collector = WiktionaryCollector(delay=0, session=FakeSession([]))
    articles = [
        Article(
            title="Искусственный интеллект",
            language="ru",
            url="u",
            links=[],
        )
    ]

    terms = collector.collect_terms(
        articles, extra_terms=["Искусственный интеллект"]
    )
    lowered = [term.lower() for term in terms]

    assert "интеллект" in lowered
    assert "искусственный" in lowered


def test_lookup_missing_term() -> None:
    session = FakeSession(
        [
            FakeResponse(
                {
                    "query": {
                        "pages": [
                            {"title": "Неттакого", "missing": True}
                        ]
                    }
                }
            )
        ]
    )

    collector = WiktionaryCollector(delay=0, session=session)
    entries = collector.lookup(["неттакого"])

    assert len(entries) == 1
    assert entries[0].found is False
