"""Сбор статей Википедии через MediaWiki API.

Ключевые отличия от первой версии:
- дедупликация по каноническому названию после редиректа, а не по
  запрошенному названию ссылки;
- полный сбор ссылок через обработку ``continue`` (plcontinue/llcontinue/
  clcontinue), а не обрезка на 50 ссылках;
- добор статей до заданного лимита: сиды из поиска, BFS по ссылкам и,
  если этого мало, следующие страницы поиска;
- проверка тематической релевантности по категориям.
"""

from __future__ import annotations

import time
from collections import deque
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import requests

from collectors.exceptions import (
    APIError,
    InvalidResponseError,
    NetworkError,
    RateLimitError,
    ServerUnavailableError,
    WikimediaError,
)
from config import (
    DEFAULT_DELAY,
    DEFAULT_LIMIT,
    DEFAULT_MAX_LINKS,
    DEFAULT_SEED_LIMIT,
    DEFAULT_TIMEOUT,
    MAX_RETRIES,
    build_user_agent,
)
from models.article import Article
from utils import first_page, iter_pages, normalize_title

# Защита от бесконечного продолжения на «статьях-хабах».
MAX_CONTINUE_PAGES = 100
# Сколько страниц поиска максимум просматриваем при доборе.
MAX_SEARCH_RESULTS = 200
SEARCH_PAGE_SIZE = 50


class WikipediaCollector:
    """Сбор статей и ссылок из заданной языковой версии Википедии."""

    def __init__(
        self,
        language: str = "ru",
        delay: float = DEFAULT_DELAY,
        session: requests.Session | None = None,
        contact: str | None = None,
        max_links: int = DEFAULT_MAX_LINKS,
        relevance: str = "soft",
    ):
        self.language = language
        self.delay = max(0.0, float(delay))
        self.api_url = f"https://{language}.wikipedia.org/w/api.php"
        self.max_links = max(0, int(max_links))
        self.relevance = relevance

        self.session = session if session is not None else requests.Session()
        self.session.headers.update(
            {
                "User-Agent": build_user_agent(contact),
                "Accept-Encoding": "gzip",
            }
        )

        self.last_request_time = 0.0
        self.stats = {
            "requests": 0,
            "duplicates": 0,
            "skipped": 0,
            "deferred": 0,
            "links_truncated": 0,
            "continue_limit_hit": 0,
        }

    # --- Сетевой слой --------------------------------------------------------

    def _get_retry_after(self, response, default: float) -> float:
        """Время ожидания из заголовка Retry-After."""

        value = response.headers.get("Retry-After")

        if not value:
            return default

        try:
            return max(0.0, float(value))
        except ValueError:
            try:
                retry_date = parsedate_to_datetime(value)

                if retry_date.tzinfo is None:
                    retry_date = retry_date.replace(tzinfo=timezone.utc)

                wait = (retry_date - datetime.now(timezone.utc)).total_seconds()

                return max(0.0, wait)
            except (TypeError, ValueError):
                return default

    def _wait_before_request(self) -> None:
        """Ограничение частоты запросов."""

        elapsed = time.monotonic() - self.last_request_time

        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)

        self.last_request_time = time.monotonic()

    def _request(self, params: dict) -> dict:
        """Запрос к MediaWiki с повторами и разбором ошибок API."""

        request_params = {
            **params,
            "format": "json",
            "formatversion": 2,
            "maxlag": 5,
        }

        for attempt in range(MAX_RETRIES):
            self._wait_before_request()

            try:
                response = self.session.get(
                    self.api_url,
                    params=request_params,
                    timeout=DEFAULT_TIMEOUT,
                )
            except requests.exceptions.Timeout:
                if attempt == MAX_RETRIES - 1:
                    raise NetworkError(
                        "Превышено время ожидания ответа Wikimedia."
                    )

                wait = min(2 ** (attempt + 1), 30)
                print(
                    f"[ПРЕДУПРЕЖДЕНИЕ] Таймаут соединения. "
                    f"Повтор через {wait} сек."
                )
                time.sleep(wait)
                continue
            except requests.exceptions.ConnectionError:
                if attempt == MAX_RETRIES - 1:
                    raise NetworkError(
                        "Не удалось подключиться к Wikimedia. "
                        "Проверьте интернет-соединение."
                    )

                wait = min(2 ** (attempt + 1), 30)
                print(
                    f"[ПРЕДУПРЕЖДЕНИЕ] Сервер недоступен. "
                    f"Повтор через {wait} сек."
                )
                time.sleep(wait)
                continue
            except requests.exceptions.RequestException as error:
                raise NetworkError(f"Ошибка HTTP-запроса: {error}") from error

            self.stats["requests"] += 1
            status = response.status_code

            if status == 429:
                wait = self._get_retry_after(
                    response, min(5 * (2 ** attempt), 60)
                )

                if attempt == MAX_RETRIES - 1:
                    raise RateLimitError(
                        "Превышен лимит запросов Wikimedia. Попробуйте позже."
                    )

                print(
                    f"[ПРЕДУПРЕЖДЕНИЕ] HTTP 429. Ожидание {wait:.1f} сек."
                )
                time.sleep(wait)
                continue

            if status in (500, 502, 503, 504):
                wait = self._get_retry_after(
                    response, min(2 ** (attempt + 1), 30)
                )

                if attempt == MAX_RETRIES - 1:
                    raise ServerUnavailableError(
                        f"Wikimedia временно недоступна (HTTP {status}). "
                        "Попробуйте позже."
                    )

                print(
                    f"[ПРЕДУПРЕЖДЕНИЕ] Ошибка сервера HTTP {status}. "
                    f"Повтор через {wait:.1f} сек."
                )
                time.sleep(wait)
                continue

            try:
                response.raise_for_status()
            except requests.exceptions.HTTPError as error:
                raise APIError(
                    f"HTTP-ошибка {status}. Проверьте запрос и доступность API."
                ) from error

            try:
                data = response.json()
            except ValueError as error:
                if attempt == MAX_RETRIES - 1:
                    raise InvalidResponseError(
                        "Wikimedia вернула некорректный JSON."
                    ) from error

                wait = min(2 ** (attempt + 1), 30)
                print(
                    f"[ПРЕДУПРЕЖДЕНИЕ] Некорректный ответ сервера. "
                    f"Повтор через {wait} сек."
                )
                time.sleep(wait)
                continue

            if "error" in data:
                api_error = data["error"]
                error_code = api_error.get("code", "unknown")
                error_info = api_error.get("info", "")

                if error_code in ("maxlag", "ratelimited"):
                    wait = min(5 * (2 ** attempt), 60)

                    if attempt == MAX_RETRIES - 1:
                        raise RateLimitError(
                            f"Ограничение Wikimedia API: "
                            f"{error_code}. {error_info}"
                        )

                    print(
                        f"[ПРЕДУПРЕЖДЕНИЕ] API {error_code}. "
                        f"Повтор через {wait} сек."
                    )
                    time.sleep(wait)
                    continue

                raise APIError(
                    f"Ошибка Wikimedia API: {error_code}. {error_info}"
                )

            return data

        raise WikimediaError("Не удалось выполнить запрос к Wikimedia.")

    # --- Поиск и статьи ------------------------------------------------------

    def search_articles(
        self,
        query: str,
        limit: int = DEFAULT_SEED_LIMIT,
        offset: int = 0,
    ) -> list[str]:
        """Возвращает названия статей по поисковому запросу."""

        titles: list[str] = []
        seen: set[str] = set()
        current_offset = max(0, offset)
        remaining = max(1, int(limit))

        while remaining > 0:
            batch = min(SEARCH_PAGE_SIZE, remaining)

            data = self._request(
                {
                    "action": "query",
                    "list": "search",
                    "srsearch": query,
                    "srnamespace": 0,
                    "srlimit": batch,
                    "sroffset": current_offset,
                }
            )

            results = (data.get("query") or {}).get("search") or []

            if not results:
                break

            for item in results:
                title = item.get("title")

                if not title:
                    continue

                key = normalize_title(title)

                if key in seen:
                    continue

                seen.add(key)
                titles.append(title)

            current_offset += len(results)
            remaining = int(limit) - len(titles)

            if len(results) < batch:
                break

        return titles

    def search_article(self, query: str) -> str | None:
        """Название первой статьи, найденной по запросу."""

        titles = self.search_articles(query, limit=1)

        return titles[0] if titles else None

    def get_article(self, title: str) -> Article | None:
        """Получает статью со всеми ссылками, категориями и langlinks."""

        params = {
            "action": "query",
            "prop": "extracts|links|pageprops|categories|langlinks|info",
            "titles": title,
            "redirects": 1,
            "explaintext": 1,
            "exsectionformat": "plain",
            "plnamespace": 0,
            "pllimit": "max",
            "cllimit": "max",
            "clshow": "!hidden",
            "lllimit": "max",
            "ppprop": "wikibase_item|disambiguation",
        }

        continuation: dict = {}
        page: dict | None = None
        text = ""
        links: list[str] = []
        categories: list[str] = []
        langlinks: dict[str, str] = {}
        iterations = 0

        while True:
            data = self._request({**params, **continuation})
            query_block = data.get("query") or {}
            pages = iter_pages(query_block)

            if not pages:
                return None

            current = pages[0]

            if current.get("missing") or current.get("invalid"):
                return None

            if page is None:
                page = current

            if not text:
                text = current.get("extract") or ""

            for link in current.get("links") or []:
                link_title = link.get("title")

                if link_title and link.get("ns", 0) == 0:
                    links.append(link_title)

            for category in current.get("categories") or []:
                category_title = category.get("title")

                if category_title:
                    categories.append(category_title)

            for langlink in current.get("langlinks") or []:
                code = langlink.get("lang")
                foreign_title = langlink.get("title")

                if code and foreign_title:
                    langlinks[code] = foreign_title

            continuation = data.get("continue") or {}

            if not continuation:
                break

            iterations += 1

            if iterations >= MAX_CONTINUE_PAGES:
                self.stats["continue_limit_hit"] += 1
                print(
                    f"[ПРЕДУПРЕЖДЕНИЕ] Достигнут предел страниц продолжения "
                    f"для статьи «{page.get('title', title)}»."
                )
                break

            if self.max_links and len(links) >= self.max_links:
                break

        if page is None:
            return None

        canonical_title = page.get("title") or title
        unique_links = self._dedupe(links)

        if self.max_links and len(unique_links) > self.max_links:
            self.stats["links_truncated"] += 1
            unique_links = unique_links[: self.max_links]

        qid = (page.get("pageprops") or {}).get("wikibase_item")

        return Article(
            title=canonical_title,
            language=self.language,
            url=self.article_url(canonical_title),
            text=text,
            links=unique_links,
            categories=self._dedupe(categories),
            qid=qid,
            langlinks=langlinks,
        )

    def get_extract(self, title: str, max_chars: int | None = None) -> str:
        """Короткий текст статьи (нужен для перевода иноязычных версий)."""

        data = self._request(
            {
                "action": "query",
                "prop": "extracts",
                "titles": title,
                "redirects": 1,
                "explaintext": 1,
                "exintro": 1,
                "exsectionformat": "plain",
            }
        )

        page = first_page(data.get("query") or {})

        if page is None or page.get("missing"):
            return ""

        text = page.get("extract") or ""

        if max_chars and max_chars > 0:
            return text[:max_chars]

        return text

    def article_url(self, title: str) -> str:
        """Ссылка на статью."""

        return (
            f"https://{self.language}.wikipedia.org/wiki/"
            + quote(title.replace(" ", "_"))
        )

    # --- Обход ---------------------------------------------------------------

    @staticmethod
    def _dedupe(values: list[str]) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()

        for value in values:
            key = normalize_title(value)

            if not key or key in seen:
                continue

            seen.add(key)
            result.append(value)

        return result

    def _is_relevant(self, article: Article, root_categories: set[str]) -> bool:
        if self.relevance == "off" or not root_categories:
            return True

        return bool(set(article.categories) & root_categories)

    def collect_articles(
        self,
        query: str,
        max_articles: int = DEFAULT_LIMIT,
        seed_limit: int = DEFAULT_SEED_LIMIT,
    ) -> list[Article]:
        """Собирает до ``max_articles`` уникальных статей."""

        if max_articles < 1:
            raise ValueError("max_articles должен быть не меньше 1")

        root_title = self.search_article(query)

        if root_title is None:
            print("[ПОИСК] Статья по запросу не найдена.")
            return []

        queue: deque[str] = deque()
        queued: set[str] = set()

        def push(title: str) -> None:
            key = normalize_title(title)

            if not key or key in queued:
                return

            queued.add(key)
            queue.append(title)

        push(root_title)

        seeds = self.search_articles(
            query, limit=max(seed_limit, max_articles)
        )

        for seed in seeds:
            push(seed)

        requested: set[str] = set()
        collected: dict[str, Article] = {}
        deferred: list[Article] = []
        root_categories: set[str] = set()
        search_offset = len(seeds)
        search_exhausted = False
        fatal = False

        while len(collected) < max_articles:
            while queue and len(collected) < max_articles:
                current_title = queue.popleft()
                key = normalize_title(current_title)

                if key in requested:
                    continue

                requested.add(key)

                try:
                    article = self.get_article(current_title)
                except (RateLimitError, NetworkError, ServerUnavailableError) as error:
                    print(f"\n[ОШИБКА] {error}")
                    fatal = True
                    break
                except (InvalidResponseError, APIError) as error:
                    print(f"[ОШИБКА API] {current_title}: {error}")
                    continue
                except (KeyError, ValueError, TypeError) as error:
                    print(f"[ОШИБКА ДАННЫХ] {current_title}: {error}")
                    continue

                if article is None:
                    self.stats["skipped"] += 1
                    print(f"[ПРОПУСК] Статья не найдена: {current_title}")
                    continue

                canonical = normalize_title(article.title)

                if canonical in collected:
                    self.stats["duplicates"] += 1
                    print(
                        f"[ПРОПУСК] Дубликат после редиректа: {article.title}"
                    )
                    continue

                if not collected:
                    # Корневая статья задаёт эталонные категории.
                    root_categories = set(article.categories)

                if collected and not self._is_relevant(article, root_categories):
                    deferred.append(article)
                    self.stats["deferred"] += 1
                    continue

                collected[canonical] = article

                print(
                    f"[{len(collected)}/{max_articles}] "
                    f"Получена статья: {article.title}"
                )

                for link in article.links:
                    push(link)

            if fatal:
                break

            if len(collected) >= max_articles:
                break

            if deferred and self.relevance != "strict":
                print(
                    f"[РЕЛЕВАНТНОСТЬ] Добор из отложенных статей: "
                    f"{len(deferred)}"
                )

                for article in deferred:
                    if len(collected) >= max_articles:
                        break

                    canonical = normalize_title(article.title)

                    if canonical in collected:
                        continue

                    collected[canonical] = article

                    print(
                        f"[{len(collected)}/{max_articles}] "
                        f"Получена статья (добор): {article.title}"
                    )

                    for link in article.links:
                        push(link)

                deferred = []
                continue

            if not search_exhausted and search_offset < MAX_SEARCH_RESULTS:
                more = self.search_articles(
                    query,
                    limit=SEARCH_PAGE_SIZE,
                    offset=search_offset,
                )

                if more:
                    search_offset += len(more)
                    added = 0

                    for seed in more:
                        before = len(queued)
                        push(seed)

                        if len(queued) > before:
                            added += 1

                    print(
                        f"[ПОИСК] Дополнительные сиды: {added} "
                        f"(смещение {search_offset})"
                    )
                    continue

                search_exhausted = True

            break

        if deferred:
            print(
                f"[РЕЛЕВАНТНОСТЬ] Отложено нерелевантных статей: "
                f"{len(deferred)}"
            )

        print(
            f"[ПОИСК] Уникальных статей: {len(collected)} из {max_articles}"
        )

        if self.stats["duplicates"]:
            print(
                f"[ПОИСК] Отброшено дубликатов после редиректов: "
                f"{self.stats['duplicates']}"
            )

        if self.stats["links_truncated"]:
            print(
                f"[ПРЕДУПРЕЖДЕНИЕ] Ссылки обрезаны по лимиту "
                f"--max-links у статей: {self.stats['links_truncated']}"
            )

        return list(collected.values())
