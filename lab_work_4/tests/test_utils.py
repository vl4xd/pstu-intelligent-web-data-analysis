
from datetime import datetime, timezone

from web_data_lab.utils.dates import is_older_than_days, parse_iso_datetime
from web_data_lab.utils.text_cleaner import (
    build_search_text,
    clean_text,
    normalize_key,
)
from web_data_lab.utils.validators import validate_item


def test_clean_text_keeps_case():
    assert clean_text("  HELLO   WORLD  ") == "HELLO WORLD"


def test_clean_text_keeps_russian_case():
    assert clean_text("  ПНИПУ   магистратура ") == "ПНИПУ магистратура"


def test_clean_text_encoding():
    assert clean_text("cafÃ©") == "café"


def test_clean_text_non_string():
    assert clean_text(None) is None
    assert clean_text(42) == 42


def test_normalize_key():
    assert normalize_key("  iPhone   14 ") == "iphone 14"
    assert normalize_key("Ёлка, 2026!") == "елка 2026"


def test_build_search_text_lowercases_only_search_field():
    search_text = build_search_text("ПНИПУ", "Новости магистратуры")

    assert search_text == "пнипу новости магистратуры"


def test_parse_iso_datetime():
    parsed = parse_iso_datetime("2026-11-21T10:00:00+00:00")

    assert parsed == datetime(2026, 11, 21, 10, tzinfo=timezone.utc)
    assert parse_iso_datetime("not a date") is None
    assert parse_iso_datetime(None) is None


def test_is_older_than_days():
    now = datetime(2026, 12, 6, tzinfo=timezone.utc)

    assert is_older_than_days("2026-12-05T10:00:00+00:00", 7, now=now) is False
    assert is_older_than_days("2026-11-01T10:00:00+00:00", 7, now=now) is True
    assert is_older_than_days("2026-11-01T10:00:00+00:00", None, now=now) is False
    assert is_older_than_days("broken", 7, now=now) is False


def test_validate_item_success():
    item = {
        "title": "Ноутбук",
        "url": "https://example.com",
    }

    assert validate_item(item) is True


def test_validate_item_missing_title():
    item = {
        "title": "",
        "url": "https://example.com",
    }

    assert validate_item(item) is False


def test_validate_item_missing_url():
    item = {
        "title": "Ноутбук",
        "url": "",
    }

    assert validate_item(item) is False
