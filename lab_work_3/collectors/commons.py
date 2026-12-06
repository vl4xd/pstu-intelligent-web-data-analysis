"""Сбор изображений из Wikimedia Commons."""

from __future__ import annotations

import time

import requests

from collectors.exceptions import WikimediaError
from config import DEFAULT_DELAY, DEFAULT_TIMEOUT, MAX_RETRIES, build_user_agent
from models.commons_image import CommonsImage
from utils import iter_pages, strip_html


class CommonsError(WikimediaError):
    """Ошибка при работе с Wikimedia Commons."""


class CommonsCollector:
    """Ищет изображения по названиям статей."""

    API_URL = "https://commons.wikimedia.org/w/api.php"

    def __init__(
        self,
        delay: float = DEFAULT_DELAY,
        session: requests.Session | None = None,
        contact: str | None = None,
    ):
        self.delay = max(0.0, float(delay))
        self.session = session if session is not None else requests.Session()
        self.session.headers.update(
            {
                "User-Agent": build_user_agent(contact),
                "Accept-Encoding": "gzip",
            }
        )

        self.last_request_time = 0.0
        self.stats = {"requests": 0}

    def _wait_before_request(self) -> None:
        elapsed = time.monotonic() - self.last_request_time

        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)

        self.last_request_time = time.monotonic()

    def _request(self, params: dict) -> dict:
        """Запрос к Commons API с повторами."""

        request_params = {**params, "format": "json", "formatversion": 2}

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
                    raise CommonsError(
                        "Превышено время ожидания ответа Commons."
                    )
                time.sleep(min(2 ** (attempt + 1), 30))
                continue
            except requests.exceptions.ConnectionError:
                if attempt == MAX_RETRIES - 1:
                    raise CommonsError(
                        "Не удалось подключиться к Wikimedia Commons."
                    )
                time.sleep(min(2 ** (attempt + 1), 30))
                continue
            except requests.exceptions.RequestException as error:
                raise CommonsError(
                    f"Ошибка HTTP-запроса к Commons: {error}"
                ) from error

            self.stats["requests"] += 1
            status = response.status_code

            if status == 429 or status >= 500:
                if attempt == MAX_RETRIES - 1:
                    raise CommonsError(
                        f"Wikimedia Commons вернул HTTP {status}."
                    )
                time.sleep(min(5 * (2 ** attempt), 60))
                continue

            try:
                response.raise_for_status()
            except requests.exceptions.HTTPError as error:
                raise CommonsError(
                    f"HTTP-ошибка {status} при обращении к Commons."
                ) from error

            try:
                data = response.json()
            except ValueError as error:
                if attempt == MAX_RETRIES - 1:
                    raise CommonsError(
                        "Wikimedia Commons вернул некорректный JSON."
                    ) from error
                time.sleep(min(2 ** (attempt + 1), 30))
                continue

            if "error" in data:
                raise CommonsError(
                    f"Ошибка API Commons: "
                    f"{data['error'].get('code', 'unknown')}."
                )

            return data

        raise CommonsError(
            "Не удалось выполнить запрос к Wikimedia Commons."
        )

    @staticmethod
    def _parse_page(page: dict) -> CommonsImage | None:
        image_info = page.get("imageinfo") or []

        if not image_info:
            return None

        info = image_info[0]
        metadata = info.get("extmetadata") or {}

        return CommonsImage(
            title=page.get("title", ""),
            article_title="",
            article_url="",
            image_url=info.get("thumburl") or info.get("url", ""),
            original_url=info.get("url", ""),
            file_page=info.get("descriptionurl", ""),
            description=strip_html(
                (metadata.get("ImageDescription") or {}).get("value", "")
            ),
            author=strip_html(
                (metadata.get("Artist") or {}).get("value", "")
            ),
            license=strip_html(
                (metadata.get("LicenseShortName") or {}).get("value", "")
            ),
            mime=info.get("mime", ""),
        )

    def search_images(self, query: str, limit: int = 3) -> list[CommonsImage]:
        """Ищет изображения по названию статьи."""

        data = self._request(
            {
                "action": "query",
                "generator": "search",
                "gsrsearch": f"filetype:bitmap {query}",
                "gsrnamespace": 6,
                "gsrlimit": max(1, int(limit)),
                "prop": "imageinfo",
                "iiprop": "url|extmetadata|mime",
                "iiurlwidth": 800,
            }
        )

        pages = iter_pages(data.get("query") or {})
        images: list[CommonsImage] = []

        for page in pages:
            image = self._parse_page(page)

            if image is not None:
                images.append(image)

        return images

    def collect_for_articles(
        self,
        articles: list,
        images_per_article: int = 3,
    ) -> list[dict]:
        """Ищет изображения для каждой собранной статьи."""

        all_images: list[dict] = []

        for index, article in enumerate(articles, start=1):
            print(
                f"[{index}/{len(articles)}] "
                f"Поиск изображений: {article.title}"
            )

            try:
                images = self.search_images(
                    query=article.title, limit=images_per_article
                )
            except CommonsError as error:
                print(f"[ОШИБКА COMMONS] {article.title}: {error}")
                continue

            for image in images:
                image.article_title = article.title
                image.article_url = article.url
                all_images.append(image.to_dict())

            print(f"  Найдено изображений: {len(images)}")

        return all_images
