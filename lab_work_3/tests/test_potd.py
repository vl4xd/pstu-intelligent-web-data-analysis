"""Тесты Picture of the Day: выбор файла, имена файлов, текст."""

from __future__ import annotations

import pytest

from collectors.potd import PictureOfTheDayCollector, POTDError
from tests.helpers import FakeResponse, FakeSession


def test_save_picture_uses_same_base_name(tmp_path) -> None:
    session = FakeSession(
        [
            FakeResponse(
                content=b"\xff\xd8jpeg",
                headers={"Content-Type": "image/jpeg"},
            )
        ]
    )
    collector = PictureOfTheDayCollector(session=session)

    picture = {
        "title": "File:Example.jpg",
        "image_url": "https://example.org/x.jpg",
        "mime": "image/jpeg",
        "description": "Описание дня",
        "author": "Jane Doe",
        "license": "CC BY-SA 4.0",
        "file_page": "https://commons.wikimedia.org/wiki/File:Example.jpg",
        "date": "2026-01-02",
    }

    collector.save_picture(picture, output_dir=tmp_path)

    image_path = tmp_path / "picture_of_the_day.jpg"
    text_path = tmp_path / "picture_of_the_day.txt"

    assert image_path.exists()
    assert text_path.exists()
    assert image_path.read_bytes() == b"\xff\xd8jpeg"

    text = text_path.read_text(encoding="utf-8")

    assert "Описание дня" in text
    assert "Jane Doe" in text
    assert "CC BY-SA 4.0" in text
    assert "2026-01-02" in text


def test_svg_is_not_a_bitmap() -> None:
    collector = PictureOfTheDayCollector(session=FakeSession([]))

    assert collector._is_bitmap(
        {"title": "File:A.jpg", "mime": "image/jpeg"}
    )
    assert not collector._is_bitmap(
        {"title": "File:A.svg", "mime": "image/svg+xml"}
    )
    assert not collector._is_bitmap(
        {"title": "File:A.tif", "mime": "image/tiff"}
    )
    assert not collector._is_bitmap(
        {"title": "File:A.webm", "mime": "video/webm"}
    )


def test_get_picture_skips_svg(monkeypatch) -> None:
    collector = PictureOfTheDayCollector(session=FakeSession([]))

    monkeypatch.setattr(
        collector,
        "_template_images",
        lambda day: ["File:A.svg", "File:B.jpg"],
    )

    infos = {
        "File:A.svg": {
            "title": "File:A.svg",
            "mime": "image/svg+xml",
            "image_url": "https://example.org/a.svg",
            "file_page": "p",
        },
        "File:B.jpg": {
            "title": "File:B.jpg",
            "mime": "image/jpeg",
            "image_url": "https://example.org/b.jpg",
            "file_page": "p",
        },
    }

    monkeypatch.setattr(
        collector, "_get_image_info", lambda title: dict(infos[title])
    )

    picture = collector.get_picture("2026-01-02")

    assert picture["title"] == "File:B.jpg"
    assert picture["date"] == "2026-01-02"


def test_invalid_date_raises() -> None:
    collector = PictureOfTheDayCollector(session=FakeSession([]))

    with pytest.raises(POTDError):
        collector.get_picture("02.01.2026")
