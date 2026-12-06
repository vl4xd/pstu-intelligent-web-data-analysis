
from datetime import datetime, timezone

import scrapy

from web_data_lab.items import NewsItem
from web_data_lab.loaders.item_loaders import NewsItemLoader
from web_data_lab.utils.dates import is_older_than_days
from web_data_lab.utils.text_cleaner import normalize_key


class NewsSpider(scrapy.Spider):
    """
    Паук для сбора публикаций с Habr.

    Источник: https://habr.com/ru/articles/
    Тип сайта: SSR.
    """

    name = "news"
    allowed_domains = ["habr.com"]

    start_urls = [
        "https://habr.com/ru/articles/"
    ]

    # Защита от бесконечной пагинации, если limit не достигается
    max_pages = 60

    def __init__(
        self,
        keywords=None,
        limit=100,
        days=None,
        *args,
        **kwargs
    ):
        super().__init__(*args, **kwargs)

        # Ключевые слова для фильтрации публикаций
        self.keywords = [
            word.strip().casefold()
            for word in (keywords or "").split(",")
            if word.strip()
        ]

        # Минимальное количество собираемых записей
        self.limit = int(limit)

        # Новости не старше N дней (None — без ограничения)
        self.days = int(days) if days not in (None, "", 0) else None

        self.collected_count = 0
        self.seen_urls = set()
        self.seen_titles = set()
        self.pages_parsed = 0

    def parse(self, response):
        """Обрабатывает страницу списка публикаций."""

        self.pages_parsed += 1

        self.logger.info(
            "Processing page %s: %s",
            self.pages_parsed,
            response.url,
        )

        articles = response.css(
            "article.tm-articles-list__item"
        )

        for article in articles:

            if self.collected_count >= self.limit:
                break

            loader = NewsItemLoader(
                item=NewsItem(),
                selector=article
            )

            loader.add_css(
                "title",
                "h2.tm-title a span::text"
            )

            loader.add_css(
                "url",
                "h2.tm-title a::attr(href)"
            )

            loader.add_value(
                "source",
                "Habr"
            )

            loader.add_css(
                "author",
                "a.tm-user-info__username::text"
            )

            loader.add_css(
                "published_at",
                "time::attr(datetime)"
            )

            loader.add_css(
                "summary",
                "div.article-formatted-body p::text"
            )

            loader.add_value(
                "collected_at",
                datetime.now(timezone.utc).isoformat()
            )

            item = loader.load_item()

            title = item.get("title", "")
            summary = item.get("summary", "")

            # Резервный способ получить summary, если абзацы не нашлись
            if not summary:
                fallback = " ".join(
                    text.strip()
                    for text in article.css(
                        "div.article-formatted-body ::text"
                    ).getall()
                    if text.strip()
                )

                if fallback:
                    item["summary"] = fallback

            # Фильтрация по ключевым словам (регистр не важен)
            if self.keywords:
                haystack = f"{title} {item.get('summary', '')}".casefold()

                if not any(
                    keyword in haystack
                    for keyword in self.keywords
                ):
                    continue

            url = item.get("url")

            if not url:
                continue

            item["url"] = response.urljoin(url)

            if item["url"] in self.seen_urls:
                continue

            title_key = normalize_key(title)

            if title_key and title_key in self.seen_titles:
                continue

            if self.days and is_older_than_days(
                item.get("published_at"),
                self.days,
            ):
                self.logger.debug(
                    "Skipped by --days: %s", item["url"]
                )
                continue

            self.seen_urls.add(item["url"])

            if title_key:
                self.seen_titles.add(title_key)

            self.collected_count += 1

            self.logger.info(
                "Collected %s/%s: %s",
                self.collected_count,
                self.limit,
                title,
            )

            yield item

        # Переход на следующую страницу
        if (
            self.collected_count < self.limit
            and self.pages_parsed < self.max_pages
        ):

            next_page = response.css(
                "a#pagination-next-page::attr(href)"
            ).get()

            if not next_page:
                next_page = response.css(
                    "a.tm-pagination__next::attr(href)"
                ).get()

            if next_page:
                yield response.follow(
                    next_page,
                    callback=self.parse,
                    errback=self.parse_error,
                )
            else:
                self.logger.info(
                    "No more pages available"
                )

        elif self.collected_count >= self.limit:
            self.logger.info(
                "Limit reached: %s records", self.collected_count
            )

    def parse_error(self, failure):
        self.logger.error(
            "News page request failed: %s", failure
        )
