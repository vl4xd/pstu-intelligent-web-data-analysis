import pytest

from preprocess import (
    clean_html_artifacts,
    load_dataset,
    preprocess_text,
)


def test_clean_html_artifacts():
    dirty = '<div>Чай&nbsp;<b>RICHARD</b>&amp; Royal</div> https://example.com'

    cleaned = clean_html_artifacts(dirty)

    assert "<div>" not in cleaned
    assert "&nbsp;" not in cleaned
    assert "https://" not in cleaned
    assert "Чай" in cleaned


def test_preprocess_removes_noise_words():
    assert preprocess_text("Первый вариант сделать возможность") == ""


def test_preprocess_normalizes_and_lemmatizes():
    result = preprocess_text("Чай чёрный листовой с ароматом")

    assert "чай" in result
    assert "черный" in result
    assert "ё" not in result


def test_preprocess_returns_empty_for_empty_input():
    assert preprocess_text("") == ""
    assert preprocess_text(None) == ""


def test_load_news_from_any_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    dataframe = load_dataset("news", limit=5)

    assert len(dataframe) == 5
    assert set(dataframe["source"]) == {"news"}
    assert dataframe["tokens"].map(len).min() > 0
    assert dataframe["doc_id"].is_unique


def test_load_mixed_combines_sources():
    dataframe = load_dataset("mixed", limit=3)

    assert len(dataframe) == 9
    assert set(dataframe["source"]) == {"news", "products", "reviews"}


def test_load_unknown_dataset():
    with pytest.raises(ValueError):
        load_dataset("unknown")
