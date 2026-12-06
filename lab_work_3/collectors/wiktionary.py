"""Сбор определений из русского Викисловаря.

Используется тот же MediaWiki API, что и в Википедии, но на домене
ru.wiktionary.org. Определения извлекаются из викитекста: строки,
начинающиеся с одного решётки-символа (``#``), внутри секции русского
языка.
"""

from __future__ import annotations

import re
import time
from urllib.parse import quote

import requests

from collectors.exceptions import WiktionaryError
from config import (
    DEFAULT_DELAY,
    DEFAULT_TIMEOUT,
    MAX_RETRIES,
    WIKTIONARY_BATCH_SIZE,
    WIKTIONARY_MAX_DEFINITIONS,
    build_user_agent,
)
from models.dictionary_entry import DictionaryEntry
from utils import iter_pages, normalize_title, strip_html

# Шаблоны частей речи, встречающиеся в русском Викисловаре.
POS_MAP = {
    "сущ": "существительное",
    "гл": "глагол",
    "прил": "прилагательное",
    "нар": "наречие",
    "нареч": "наречие",
    "мест": "местоимение",
    "числ": "числительное",
    "предл": "предлог",
    "союз": "союз",
    "част": "частица",
    "межд": "междометие",
    "прич": "причастие",
    "деепр": "деепричастие",
    "предик": "предикатив",
    "вводн": "вводное слово",
    "фраз": "фразеологизм",
    "погов": "поговорка",
    "посл": "пословица",
    "аббр": "аббревиатура",
    "собств": "имя собственное",
    "топоним": "топоним",
}

_LANG_SECTION_RE = re.compile(
    r"^=+\s*(?:\{\{\s*lang\s*\|\s*ru\s*\}\}"
    r"|\{\{\s*-ru-\s*\}\}"
    r"|Русский)\s*=+\s*$",
    re.MULTILINE,
)
_NEXT_LANG_RE = re.compile(
    r"^=+\s*(?:\{\{\s*lang\s*\|\s*[a-z-]+\s*\}\}"
    r"|\{\{\s*-[a-z-]+-\s*\}\})\s*=+\s*$",
    re.MULTILINE,
)
_MEANING_RE = re.compile(r"^=+\s*Значение\s*=+\s*$", re.MULTILINE)
_HEADING_RE = re.compile(r"^=+[^=\n]+=+\s*$", re.MULTILINE)
_DEFINITION_RE = re.compile(r"^#(?![#*:;])\s*(.+)$")
_HEADER_POS_RE = re.compile(r"^===\s*\{\{\s*([^}|]+)")
_TEMPLATE_POS_RE = re.compile(r"^\{\{\s*([а-яёa-z\-]+)")
_TEMPLATE_RE = re.compile(r"\{\{[^{}]*\}\}")
_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_REF_RE = re.compile(r"<ref[^>]*>.*?</ref>|<ref[^>]*/>", re.IGNORECASE | re.DOTALL)
_LINK_WITH_LABEL_RE = re.compile(r"\[\[([^\]|]+)\|([^\]]+)\]\]")
_LINK_RE = re.compile(r"\[\[([^\]]+)\]\]")
_EXTERNAL_WITH_LABEL_RE = re.compile(r"\[https?://\S+\s+([^\]]+)\]")
_EXTERNAL_RE = re.compile(r"\[https?://\S+\]")
_APOSTROPHE_RE = re.compile(r"'{2,5}")
_PARENTHESIS_RE = re.compile(r"\s*\([^)]*\)\s*$")
_WORD_RE = re.compile(r"[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z\-]{3,}")

# Служебные слова, которые бессмысленно искать в словаре.
STOPWORDS = frozenset(
    """
    даже если или ни быть был была были было него до вас нибудь опять уж вам
    ведь там потом себя ничего ей может они тут где есть надо ней для мы тебя
    их чем была сам чтоб без будто чего раз тоже себе под будет тогда кто этот
    того потому этого какой совсем ним здесь этом один почти мой тем чтобы нее
    сейчас куда зачем всех никогда можно при наконец два об другой хоть после
    над больше тот через эти нас про всего них какая много разве три эту моя
    впрочем хорошо свою этой перед иногда лучше чуть том нельзя такой им более
    всегда конечно всю между также очень через чтобы когда только этого
    the and for with that this from are was were has have had not but they
    their its into about over under than then when where which who whom what
    how why all any can will would could should may might must been being does
    did doing
    """.split()
)


class WiktionaryCollector:
    """Определения терминов из ru.wiktionary.org."""

    API_URL = "https://ru.wiktionary.org/w/api.php"

    def __init__(
        self,
        delay: float = DEFAULT_DELAY,
        session: requests.Session | None = None,
        contact: str | None = None,
        max_definitions: int = WIKTIONARY_MAX_DEFINITIONS,
        language: str = "ru",
    ):
        self.delay = max(0.0, float(delay))
        self.max_definitions = max(1, int(max_definitions))
        self.language = language

        self.session = session if session is not None else requests.Session()
        self.session.headers.update(
            {
                "User-Agent": build_user_agent(contact),
                "Accept-Encoding": "gzip",
            }
        )

        self.last_request_time = 0.0
        self.stats = {"requests": 0, "found": 0}

    # --- Сеть ----------------------------------------------------------------

    def _wait_before_request(self) -> None:
        elapsed = time.monotonic() - self.last_request_time

        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)

        self.last_request_time = time.monotonic()

    def _request(self, params: dict) -> dict:
        request_params = {
            **params,
            "format": "json",
            "formatversion": 2,
        }

        for attempt in range(MAX_RETRIES):
            self._wait_before_request()

            try:
                response = self.session.get(
                    self.API_URL,
                    params=request_params,
                    timeout=DEFAULT_TIMEOUT,
                )
            except requests.exceptions.Timeout:
                if attempt == MAX_RETRIES - 1:
                    raise WiktionaryError(
                        "Превышено время ожидания ответа Викисловаря."
                    )
                time.sleep(min(2 ** (attempt + 1), 30))
                continue
            except requests.exceptions.ConnectionError:
                if attempt == MAX_RETRIES - 1:
                    raise WiktionaryError(
                        "Не удалось подключиться к Викисловарю."
                    )
                time.sleep(min(2 ** (attempt + 1), 30))
                continue
            except requests.exceptions.RequestException as error:
                raise WiktionaryError(
                    f"Ошибка HTTP-запроса к Викисловарю: {error}"
                ) from error

            self.stats["requests"] += 1
            status = response.status_code

            if status == 429 or status >= 500:
                if attempt == MAX_RETRIES - 1:
                    raise WiktionaryError(
                        f"Викисловарь вернул HTTP {status}."
                    )
                time.sleep(min(5 * (2 ** attempt), 60))
                continue

            try:
                response.raise_for_status()
            except requests.exceptions.HTTPError as error:
                raise WiktionaryError(
                    f"HTTP-ошибка {status} при обращении к Викисловарю."
                ) from error

            try:
                data = response.json()
            except ValueError as error:
                if attempt == MAX_RETRIES - 1:
                    raise WiktionaryError(
                        "Викисловарь вернул некорректный JSON."
                    ) from error
                time.sleep(min(2 ** (attempt + 1), 30))
                continue

            if "error" in data:
                raise WiktionaryError(
                    f"Ошибка API Викисловаря: "
                    f"{data['error'].get('code', 'unknown')}."
                )

            return data

        raise WiktionaryError("Не удалось выполнить запрос к Викисловарю.")

    # --- Разбор викитекста ---------------------------------------------------

    @staticmethod
    def _language_section(wikitext: str) -> str:
        match = _LANG_SECTION_RE.search(wikitext)

        if not match:
            return wikitext

        start = match.end()
        next_language = _NEXT_LANG_RE.search(wikitext, start)

        if next_language:
            return wikitext[start:next_language.start()]

        return wikitext[start:]

    @staticmethod
    def _definitions_block(section: str) -> str:
        """Оставляет только подраздел «Значение».

        Без этого в определения попадают синонимы, антонимы и примеры,
        которые в Викисловаре тоже оформлены строками с решёткой.
        """

        match = _MEANING_RE.search(section)

        if not match:
            return section

        rest = section[match.end():]
        next_heading = _HEADING_RE.search(rest)

        if next_heading:
            return rest[:next_heading.start()]

        return rest

    @staticmethod
    def _clean(text: str) -> str:
        text = _COMMENT_RE.sub(" ", text)
        text = _REF_RE.sub(" ", text)

        for _ in range(10):
            cleaned = _TEMPLATE_RE.sub(" ", text)

            if cleaned == text:
                break

            text = cleaned

        text = _LINK_WITH_LABEL_RE.sub(r"\2", text)
        text = _LINK_RE.sub(r"\1", text)
        text = _EXTERNAL_WITH_LABEL_RE.sub(r"\1", text)
        text = _EXTERNAL_RE.sub(" ", text)
        text = _APOSTROPHE_RE.sub("", text)
        text = strip_html(text)

        return re.sub(r"\s+", " ", text).strip(" .;:—-")

    @staticmethod
    def _part_of_speech(section: str) -> str:
        for line in section.splitlines():
            stripped = line.strip()

            header = _HEADER_POS_RE.match(stripped)

            if header:
                name = header.group(1).strip().lower()
                name = re.sub(r"-(ru|en)$", "", name)

                if name in POS_MAP:
                    return POS_MAP[name]

            template = _TEMPLATE_POS_RE.match(stripped)

            if template:
                name = template.group(1).strip().lower()
                name = re.sub(r"-(ru|en)$", "", name)

                if name in POS_MAP:
                    return POS_MAP[name]

        return ""

    def parse_entry(self, term: str, wikitext: str) -> DictionaryEntry:
        """Разбирает викитекст статьи словаря."""

        section = self._language_section(wikitext)
        block = self._definitions_block(section)
        definitions: list[str] = []

        for line in block.splitlines():
            match = _DEFINITION_RE.match(line.strip())

            if not match:
                continue

            definition = self._clean(match.group(1))

            if definition:
                definitions.append(definition)

            if len(definitions) >= self.max_definitions:
                break

        return DictionaryEntry(
            term=term,
            url=f"https://ru.wiktionary.org/wiki/"
            + quote(term.replace(" ", "_")),
            found=bool(definitions),
            part_of_speech=self._part_of_speech(section),
            definitions=definitions,
            language=self.language,
        )

    # --- Запросы -------------------------------------------------------------

    def _fetch_batch(self, terms: list[str]) -> dict[str, str]:
        """Возвращает викитекст статей словаря для пачки терминов."""

        data = self._request(
            {
                "action": "query",
                "prop": "revisions",
                "rvprop": "content",
                "rvslots": "main",
                "titles": "|".join(terms),
                "redirects": 1,
            }
        )

        query_block = data.get("query") or {}
        pages = iter_pages(query_block)

        normalized = {
            item.get("from"): item.get("to")
            for item in query_block.get("normalized") or []
            if item.get("from") and item.get("to")
        }
        redirects = {
            item.get("from"): item.get("to")
            for item in query_block.get("redirects") or []
            if item.get("from") and item.get("to")
        }

        by_title: dict[str, str] = {}

        for page in pages:
            if page.get("missing"):
                continue

            revisions = page.get("revisions") or []

            if not revisions:
                continue

            slots = revisions[0].get("slots") or {}
            main = slots.get("main") or {}
            content = main.get("content")

            if content:
                by_title[page.get("title", "")] = content

        result: dict[str, str] = {}

        for term in terms:
            resolved = normalized.get(term, term)
            guard = 0

            while resolved in redirects and guard < 5:
                resolved = redirects[resolved]
                guard += 1

            content = by_title.get(resolved)

            if content is not None:
                result[term] = content

        return result

    @staticmethod
    def _variants(term: str) -> list[str]:
        """Варианты написания: ru.wiktionary различает регистр первой буквы."""

        variants = [term]
        first_lower = term[:1].lower() + term[1:]

        if first_lower not in variants:
            variants.append(first_lower)

        fully_lower = term.lower()

        if fully_lower not in variants:
            variants.append(fully_lower)

        return variants

    def lookup(self, terms: list[str]) -> list[DictionaryEntry]:
        """Ищет определения для списка терминов."""

        unique: list[str] = []
        seen: set[str] = set()

        for term in terms:
            cleaned = (term or "").strip()

            if len(cleaned) < 2:
                continue

            key = normalize_title(cleaned)

            if key in seen:
                continue

            seen.add(key)
            unique.append(cleaned)

        variants_by_term: dict[str, list[str]] = {}
        all_variants: list[str] = []
        seen_variants: set[str] = set()

        for term in unique:
            variants = self._variants(term)
            variants_by_term[term] = variants

            for variant in variants:
                # Регистр здесь важен, поэтому сравниваем точные строки,
                # а не normalize_title (он приводит к нижнему регистру).
                if variant in seen_variants:
                    continue

                seen_variants.add(variant)
                all_variants.append(variant)

        contents: dict[str, str] = {}

        for start in range(0, len(all_variants), WIKTIONARY_BATCH_SIZE):
            batch = all_variants[start:start + WIKTIONARY_BATCH_SIZE]
            contents.update(self._fetch_batch(batch))

        entries: list[DictionaryEntry] = []

        for term in unique:
            wikitext = None

            for variant in variants_by_term[term]:
                if variant in contents:
                    wikitext = contents[variant]
                    break

            if wikitext is None:
                entries.append(
                    DictionaryEntry(
                        term=term,
                        url=(
                            "https://ru.wiktionary.org/wiki/"
                            + quote(term.replace(" ", "_"))
                        ),
                        found=False,
                        language=self.language,
                    )
                )
                continue

            entries.append(self.parse_entry(term, wikitext))

        self.stats["found"] = sum(1 for entry in entries if entry.found)

        return entries

    def collect_terms(
        self,
        articles: list,
        extra_terms: list[str] | None = None,
        max_words: int = 25,
    ) -> list[str]:
        """Термины для словаря: запрос, названия статей и значимые слова."""

        terms: list[str] = list(extra_terms or [])
        frequency: dict[str, int] = {}

        def add_words(text: str) -> None:
            for word in _WORD_RE.findall(text or ""):
                lowered = word.lower()

                if lowered in STOPWORDS:
                    continue

                frequency[lowered] = frequency.get(lowered, 0) + 1

        for term in terms:
            add_words(term)

        for article in articles:
            terms.append(article.title)

            short = _PARENTHESIS_RE.sub("", article.title).strip()

            if short and short != article.title:
                terms.append(short)

            add_words(article.title)

        popular = sorted(
            frequency,
            key=lambda word: (-frequency[word], -len(word)),
        )[:max_words]

        terms.extend(popular)

        return terms

    def collect_for_articles(
        self,
        articles: list,
        extra_terms: list[str] | None = None,
    ) -> list[dict]:
        """Собирает определения для запроса, статей и их ключевых слов."""

        terms = self.collect_terms(articles, extra_terms)
        entries = self.lookup(terms)

        print(
            f"[СЛОВАРЬ] Терминов: {len(entries)}, "
            f"найдено определений: {self.stats['found']}"
        )

        return [entry.to_dict() for entry in entries]
