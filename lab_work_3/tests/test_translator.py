"""Тесты автоперевода: цепочка сервисов, кэш, деградация."""

from __future__ import annotations

from collectors.exceptions import TranslationError, WikimediaError
from collectors.translator import TranslationService, Translator
from models.article import Article


class FakeWiki:
    def __init__(self, text: str = "AI is a field of computer science."):
        self.text = text

    def get_extract(self, title: str, max_chars: int | None = None) -> str:
        if max_chars:
            return self.text[:max_chars]

        return self.text


class BrokenWiki:
    def get_extract(self, title: str, max_chars: int | None = None) -> str:
        raise WikimediaError("сеть недоступна")


class FakeTranslator:
    def __init__(self):
        self.calls: list[tuple[str, str]] = []

    def translate(self, text: str, source: str) -> str:
        self.calls.append((source, text))
        return f"[{source}->ru] {text}"


class FakeBackend:
    def __init__(self):
        self.calls = 0

    def translate(self, text: str) -> str:
        self.calls += 1
        return f"RU:{text}"


def test_translation_service_fills_article() -> None:
    article = Article(
        title="Искусственный интеллект",
        language="ru",
        url="https://ru.wikipedia.org/wiki/...",
        langlinks={"en": "Artificial intelligence"},
    )

    service = TranslationService(
        wikipedia_factory=lambda language: FakeWiki(),
        translator=FakeTranslator(),
        languages=("en",),
        max_chars=1000,
    )

    stats = service.translate_articles([article])
    entry = article.translations["en"]

    assert stats["translated"] == 1
    assert entry["translated"] is True
    assert entry["text_ru"].startswith("[en->ru]")
    assert entry["title"] == "Artificial intelligence"


def test_translation_failure_is_reported_not_raised() -> None:
    article = Article(
        title="Статья",
        language="ru",
        url="u",
        langlinks={"de": "Artikel"},
    )

    service = TranslationService(
        wikipedia_factory=lambda language: BrokenWiki(),
        translator=FakeTranslator(),
        languages=("de",),
    )

    stats = service.translate_articles([article])
    entry = article.translations["de"]

    assert stats["translated"] == 0
    assert stats["failed"] == 1
    assert entry["translated"] is False
    assert "сеть недоступна" in entry["error"]
    assert service.warnings


def test_gtx_backend_parses_json(monkeypatch) -> None:
    translator = Translator(backends=("gtx",), min_interval=0)
    payload = [[["Привет", "Hello", None, None, 3]], None, "en"]

    monkeypatch.setattr(
        translator, "_request_json", lambda *args, **kwargs: payload
    )

    assert translator.translate("Hello", source="en") == "Привет"


def test_clients5_backend_joins_strings(monkeypatch) -> None:
    translator = Translator(backends=("clients5",), min_interval=0)

    monkeypatch.setattr(
        translator,
        "_request_json",
        lambda *args, **kwargs: ["Привет", "мир"],
    )

    assert translator.translate("Hello world", source="en") == "Привет мир"


def test_mymemory_splits_long_text(monkeypatch) -> None:
    translator = Translator(backends=("mymemory",), min_interval=0)
    queries: list[str] = []

    def fake_request(method, url, **kwargs):
        queries.append(kwargs["params"]["q"])

        return {
            "responseStatus": 200,
            "responseData": {"translatedText": "ок"},
        }

    monkeypatch.setattr(translator, "_request_json", fake_request)

    result = translator.translate("a" * 1000, source="en")

    assert result == "ок ок ок"
    assert len(queries) == 3
    assert all(len(query) <= 480 for query in queries)


def test_fallback_between_backends(monkeypatch) -> None:
    translator = Translator(backends=("gtx", "mymemory"), min_interval=0)
    calls: list[str] = []

    def broken(text, source):
        calls.append("gtx")
        raise TranslationError("HTTP 429")

    def working(text, source):
        calls.append("mymemory")
        return "перевод"

    monkeypatch.setattr(translator, "_translate_gtx", broken)
    monkeypatch.setattr(translator, "_translate_mymemory", working)

    assert translator.translate("text", source="en") == "перевод"
    assert calls == ["gtx", "mymemory"]


def test_all_backends_fail(monkeypatch) -> None:
    translator = Translator(backends=("gtx", "mymemory"), min_interval=0)

    def broken(text, source):
        raise TranslationError("нет сети")

    monkeypatch.setattr(translator, "_translate_gtx", broken)
    monkeypatch.setattr(translator, "_translate_mymemory", broken)

    try:
        translator.translate("text", source="en")
    except TranslationError as error:
        assert "нет доступных переводчиков" in str(error)
    else:  # pragma: no cover
        raise AssertionError("Ожидалась TranslationError")


def test_translator_uses_cache(tmp_path) -> None:
    translator = Translator(
        cache_path=tmp_path / "translations.json",
        backends=("deep",),
        min_interval=0,
    )
    backend = FakeBackend()
    translator._deep_backends["en"] = backend

    first = translator.translate("hello", source="en")
    second = translator.translate("hello", source="en")

    assert first == second == "RU:hello"
    assert backend.calls == 1
    assert (tmp_path / "translations.json").exists()


def test_translator_returns_text_for_same_language() -> None:
    translator = Translator(target="ru", min_interval=0)

    assert translator.translate("текст", source="ru") == "текст"
