"""Автоперевод иноязычных версий статей.

Иноязычные версии берутся из langlinks статьи Википедии, текст —
из соответствующей языковой версии. Перевод выполняется цепочкой
бесплатных сервисов без API-ключа:

1. Google Translate (JSON-эндпоинт gtx);
2. deep-translator (официальная обёртка, если установлена);
3. MyMemory API.

Если сервис отвечает ошибкой, он временно отключается, и перевод
продолжается следующим. Все успешные переводы кэшируются.
"""

from __future__ import annotations

import html
import json
import time
from pathlib import Path
from typing import Callable, TYPE_CHECKING
from urllib.parse import quote

import requests

from collectors.exceptions import TranslationError, WikimediaError
from config import (
    DEFAULT_TRANSLATE_CHARS,
    DEFAULT_TRANSLATION_LANGUAGES,
    TRANSLATE_CHUNK_SIZE,
    build_user_agent,
)
from utils import chunk_text, sha1_text

if TYPE_CHECKING:  # pragma: no cover - только для аннотаций
    from collectors.wikipedia import WikipediaCollector

GOOGLE_GTX_URL = "https://translate.googleapis.com/translate_a/single"
GOOGLE_GTX_COM_URL = "https://translate.google.com/translate_a/single"
CLIENTS5_URL = "https://clients5.google.com/translate_a/t"
MYMEMORY_URL = "https://api.mymemory.translated.net/get"

# clients5/gtx переводят длинный текст, но URL не должен быть слишком длинным.
GOOGLE_CHUNK_SIZE = 1200
CLIENTS5_CHUNK_SIZE = 1200
# MyMemory принимает не больше 500 символов за запрос.
MYMEMORY_CHUNK_SIZE = 480


def _flatten_strings(value) -> str:
    """Собирает перевод из ответа вида ["текст"] или [["перевод", "оригинал"]].

    Если элемент — пара, берём только перевод, иначе в результат попал бы
    и исходный текст.
    """

    if isinstance(value, str):
        return value

    if isinstance(value, list):
        parts: list[str] = []

        for item in value:
            if isinstance(item, list):
                if item and isinstance(item[0], str):
                    parts.append(item[0])
                else:
                    parts.append(_flatten_strings(item))
            elif isinstance(item, str):
                parts.append(item)

        return " ".join(part for part in parts if part)

    return ""


class Translator:
    """Переводчик с цепочкой сервисов и дисковым кэшем."""

    def __init__(
        self,
        target: str = "ru",
        cache_path: str | Path | None = None,
        chunk_size: int = TRANSLATE_CHUNK_SIZE,
        timeout: float = 20.0,
        min_interval: float = 0.7,
        backends: tuple[str, ...] = (
            "clients5",
            "gtx",
            "gtx_com",
            "deep",
            "mymemory",
        ),
        session: requests.Session | None = None,
    ):
        self.target = target
        self.chunk_size = max(200, int(chunk_size))
        self.timeout = max(5.0, float(timeout))
        self.min_interval = max(0.0, float(min_interval))
        self.backends = tuple(backends)

        self.cache_path = Path(cache_path) if cache_path else None
        self._cache: dict[str, str] = self._load_cache()
        self._deep_backends: dict[str, object] = {}

        self._session = session if session is not None else requests.Session()
        self._session.headers.update(
            {
                "User-Agent": build_user_agent(),
                "Accept-Encoding": "gzip",
            }
        )

        self._last_call = 0.0
        self._failures = {name: 0 for name in self.backends}
        self._disabled: set[str] = set()

    # --- Кэш -----------------------------------------------------------------

    def _load_cache(self) -> dict[str, str]:
        if self.cache_path is None or not self.cache_path.exists():
            return {}

        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

        if not isinstance(data, dict):
            return {}

        return {
            key: value
            for key, value in data.items()
            if isinstance(key, str) and isinstance(value, str)
        }

    def _save_cache(self) -> None:
        if self.cache_path is None:
            return

        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.cache_path.with_suffix(
                self.cache_path.suffix + ".tmp"
            )
            tmp_path.write_text(
                json.dumps(self._cache, ensure_ascii=False),
                encoding="utf-8",
            )
            tmp_path.replace(self.cache_path)
        except OSError:
            # Кэш — оптимизация, а не критичный результат.
            pass

    # --- Вспомогательное -----------------------------------------------------

    def _pace(self) -> None:
        """Пауза между запросами к переводчикам."""

        elapsed = time.monotonic() - self._last_call

        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)

        self._last_call = time.monotonic()

    def _request_json(self, method: str, url: str, **kwargs) -> dict | list:
        self._pace()

        try:
            response = self._session.request(
                method, url, timeout=self.timeout, **kwargs
            )
        except requests.exceptions.RequestException as error:
            raise TranslationError(f"сетевая ошибка: {error}") from error

        if response.status_code == 429:
            raise TranslationError("HTTP 429: слишком много запросов")

        if response.status_code >= 400:
            raise TranslationError(f"HTTP {response.status_code}")

        try:
            return response.json()
        except ValueError as error:
            raise TranslationError(
                "переводчик вернул некорректный JSON"
            ) from error

    # --- Бэкенды -------------------------------------------------------------

    def _google_single(self, url: str, text: str, source: str) -> str:
        """Перевод через JSON-эндпоинт Google (gtx или translate.google.com)."""

        pieces: list[str] = []

        for chunk in chunk_text(text, GOOGLE_CHUNK_SIZE):
            data = self._request_json(
                "get",
                url,
                params={
                    "client": "gtx",
                    "sl": source,
                    "tl": self.target,
                    "dt": "t",
                    "q": chunk,
                },
            )

            try:
                segments = data[0] or []
                translated = "".join(
                    segment[0]
                    for segment in segments
                    if isinstance(segment, list) and segment and segment[0]
                )
            except (IndexError, TypeError, KeyError) as error:
                raise TranslationError(
                    "не удалось разобрать ответ Google"
                ) from error

            translated = translated.strip()

            if not translated:
                raise TranslationError("Google вернул пустой перевод")

            pieces.append(translated)

        return " ".join(pieces)

    def _translate_gtx(self, text: str, source: str) -> str:
        return self._google_single(GOOGLE_GTX_URL, text, source)

    def _translate_gtx_com(self, text: str, source: str) -> str:
        return self._google_single(GOOGLE_GTX_COM_URL, text, source)

    def _translate_clients5(self, text: str, source: str) -> str:
        """Словарный эндпоинт Google (clients5), устойчивый к лимитам."""

        pieces: list[str] = []

        for chunk in chunk_text(text, CLIENTS5_CHUNK_SIZE):
            data = self._request_json(
                "get",
                CLIENTS5_URL,
                params={
                    "client": "dict-chrome-ex",
                    "sl": source,
                    "tl": self.target,
                    "q": chunk,
                },
            )

            translated = _flatten_strings(data).strip()

            if not translated:
                raise TranslationError("clients5 вернул пустой перевод")

            pieces.append(translated)

        return " ".join(pieces)

    def _translate_mymemory(self, text: str, source: str) -> str:
        """MyMemory API — резервный переводчик (лимит 500 символов)."""

        pieces: list[str] = []

        for chunk in chunk_text(text, MYMEMORY_CHUNK_SIZE):
            data = self._request_json(
                "get",
                MYMEMORY_URL,
                params={"q": chunk, "langpair": f"{source}|{self.target}"},
            )

            if not isinstance(data, dict):
                raise TranslationError("MyMemory вернул неожиданный ответ")

            translated = (
                (data.get("responseData") or {}).get("translatedText") or ""
            )
            status = data.get("responseStatus")

            if str(status) != "200" or not translated.strip():
                details = data.get("responseDetails") or status
                raise TranslationError(f"MyMemory: {details}")

            pieces.append(html.unescape(translated).strip())

        return " ".join(pieces)

    def _get_deep_backend(self, source: str):
        if source in self._deep_backends:
            return self._deep_backends[source]

        try:
            from deep_translator import GoogleTranslator
        except ImportError as error:
            raise TranslationError(
                "Пакет deep-translator не установлен."
            ) from error

        try:
            backend = GoogleTranslator(source=source, target=self.target)
        except Exception as error:  # pragma: no cover - зависит от версии
            raise TranslationError(
                f"Не удалось создать переводчик {source}->{self.target}: "
                f"{error}"
            ) from error

        self._deep_backends[source] = backend

        return backend

    def _translate_deep(self, text: str, source: str) -> str:
        """deep-translator с принудительным сетевым таймаутом."""

        backend = self._get_deep_backend(source)
        self._pace()

        original_get = requests.get

        def guarded_get(*args, **kwargs):
            kwargs.setdefault("timeout", self.timeout)
            return original_get(*args, **kwargs)

        requests.get = guarded_get

        try:
            translated = backend.translate(text)
        except Exception as error:
            raise TranslationError(str(error)) from error
        finally:
            requests.get = original_get

        if not translated:
            raise TranslationError("deep-translator вернул пустой результат")

        return translated

    def _candidates(self):
        mapping = {
            "clients5": self._translate_clients5,
            "gtx": self._translate_gtx,
            "gtx_com": self._translate_gtx_com,
            "deep": self._translate_deep,
            "mymemory": self._translate_mymemory,
        }

        for name in self.backends:
            if name in self._disabled or name not in mapping:
                continue

            yield name, mapping[name]

    def _translate_chunk(self, text: str, source: str) -> str:
        errors: list[str] = []

        for name, backend in self._candidates():
            try:
                result = backend(text, source)
            except Exception as error:
                self._failures[name] = self._failures.get(name, 0) + 1

                if self._failures[name] >= 2:
                    self._disabled.add(name)

                errors.append(f"{name}: {error}")
                continue

            if result:
                self._failures[name] = 0
                return result

        raise TranslationError(
            "нет доступных переводчиков (" + "; ".join(errors) + ")"
            if errors
            else "нет доступных переводчиков"
        )

    # --- Публичный интерфейс -------------------------------------------------

    def translate(self, text: str, source: str) -> str:
        """Переводит текст на целевой язык."""

        text = (text or "").strip()

        if not text:
            return ""

        if source == self.target:
            return text

        cache_key = sha1_text(f"{source}:{self.target}:{text}")

        cached = self._cache.get(cache_key)

        if cached:
            return cached

        chunks = chunk_text(text, self.chunk_size)
        translated_chunks = [
            self._translate_chunk(chunk, source) for chunk in chunks
        ]
        result = " ".join(translated_chunks).strip()

        if result:
            self._cache[cache_key] = result
            self._save_cache()

        return result


class TranslationService:
    """Переводит иноязычные версии собранных статей."""

    def __init__(
        self,
        wikipedia_factory: Callable[[str], "WikipediaCollector"],
        translator: Translator | None = None,
        languages: tuple[str, ...] = DEFAULT_TRANSLATION_LANGUAGES,
        max_chars: int = DEFAULT_TRANSLATE_CHARS,
    ):
        self.wikipedia_factory = wikipedia_factory
        self.translator = translator or Translator()
        self.languages = tuple(languages)
        self.max_chars = max(0, int(max_chars))
        self.warnings: list[str] = []
        self._clients: dict[str, "WikipediaCollector"] = {}

    def _client(self, language: str) -> "WikipediaCollector":
        if language not in self._clients:
            self._clients[language] = self.wikipedia_factory(language)

        return self._clients[language]

    def translate_articles(self, articles: list) -> dict:
        """Заполняет ``article.translations`` и возвращает статистику."""

        translated = 0
        failed = 0

        for index, article in enumerate(articles, start=1):
            for language in self.languages:
                title = (article.langlinks or {}).get(language)

                if not title:
                    continue

                url = (
                    f"https://{language}.wikipedia.org/wiki/"
                    + quote(title.replace(" ", "_"))
                )

                entry = {
                    "title": title,
                    "url": url,
                    "text": "",
                    "text_ru": "",
                    "translated": False,
                }

                try:
                    text = self._client(language).get_extract(
                        title, max_chars=self.max_chars
                    )
                    entry["text"] = text

                    if text:
                        entry["text_ru"] = self.translator.translate(
                            text, source=language
                        )
                        entry["translated"] = bool(entry["text_ru"])
                except (TranslationError, WikimediaError) as error:
                    entry["error"] = str(error)
                    self.warnings.append(
                        f"Перевод «{article.title}» [{language}]: {error}"
                    )

                article.translations[language] = entry

                if entry["translated"]:
                    translated += 1
                else:
                    failed += 1

            if index % 5 == 0 or index == len(articles):
                print(
                    f"[ПЕРЕВОД] {index}/{len(articles)} статей, "
                    f"переведено фрагментов: {translated}"
                )

        return {"translated": translated, "failed": failed}
