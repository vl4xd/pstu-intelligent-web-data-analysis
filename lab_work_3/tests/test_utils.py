"""Тесты вспомогательных функций."""

from __future__ import annotations

import pytest

from utils import (
    chunk_text,
    first_page,
    iter_pages,
    normalize_title,
    sha1_text,
    strip_html,
)


def test_strip_html_removes_anchor() -> None:
    raw = '<a href="//commons.wikimedia.org/wiki/User:Jebulon">Jebulon</a>'
    assert strip_html(raw) == "Jebulon"


def test_strip_html_unescapes_entities() -> None:
    assert strip_html("AT&amp;T &lt;lab&gt;") == "AT&T <lab>"


def test_strip_html_handles_none_and_non_string() -> None:
    assert strip_html(None) == ""
    assert strip_html(42) == "42"


def test_normalize_title() -> None:
    assert normalize_title("  Искусственный_интеллект ") == (
        "искусственный интеллект"
    )


def test_chunk_text_respects_size() -> None:
    text = "word " * 200
    chunks = chunk_text(text, 100)

    assert sum(len(chunk) for chunk in chunks) > 0
    assert all(len(chunk) <= 100 for chunk in chunks)


def test_chunk_text_empty() -> None:
    assert chunk_text("", 10) == []


def test_chunk_text_rejects_bad_size() -> None:
    with pytest.raises(ValueError):
        chunk_text("text", 0)


def test_sha1_text_is_stable() -> None:
    assert sha1_text("abc") == sha1_text("abc")
    assert sha1_text("abc") != sha1_text("abd")


def test_iter_pages_supports_both_formats() -> None:
    assert iter_pages({"pages": [{"title": "A"}]}) == [{"title": "A"}]
    assert iter_pages({"pages": {"1": {"title": "A"}}}) == [{"title": "A"}]
    assert iter_pages({}) == []


def test_first_page() -> None:
    assert first_page({"pages": [{"title": "A"}]}) == {"title": "A"}
    assert first_page({}) is None
