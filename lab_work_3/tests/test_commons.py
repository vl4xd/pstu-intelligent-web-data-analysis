"""Тесты Wikimedia Commons: очистка автора и разбор ответа."""

from __future__ import annotations

from collectors.commons import CommonsCollector
from tests.helpers import FakeResponse, FakeSession


def test_author_html_is_stripped() -> None:
    page = {
        "title": "File:Example.jpg",
        "imageinfo": [
            {
                "url": "https://upload.wikimedia.org/full.jpg",
                "thumburl": "https://upload.wikimedia.org/thumb.jpg",
                "descriptionurl": "https://commons.wikimedia.org/wiki/File:Example.jpg",
                "mime": "image/jpeg",
                "extmetadata": {
                    "Artist": {
                        "value": (
                            '<a href="//commons.wikimedia.org/wiki/'
                            'User:Jebulon">Jebulon</a>'
                        )
                    },
                    "LicenseShortName": {"value": "CC BY-SA 4.0"},
                    "ImageDescription": {"value": "<p>Пример</p>"},
                },
            }
        ],
    }

    image = CommonsCollector._parse_page(page)

    assert image is not None
    assert image.author == "Jebulon"
    assert "<a" not in image.author
    assert image.license == "CC BY-SA 4.0"
    assert image.description == "Пример"
    assert image.mime == "image/jpeg"


def test_search_images_returns_dataclasses() -> None:
    session = FakeSession(
        [
            FakeResponse(
                {
                    "query": {
                        "pages": [
                            {
                                "title": "File:A.jpg",
                                "imageinfo": [
                                    {
                                        "url": "u",
                                        "mime": "image/jpeg",
                                        "extmetadata": {},
                                    }
                                ],
                            }
                        ]
                    }
                }
            )
        ]
    )

    collector = CommonsCollector(delay=0, session=session)
    images = collector.search_images("тест", limit=1)

    assert len(images) == 1
    assert images[0].title == "File:A.jpg"
