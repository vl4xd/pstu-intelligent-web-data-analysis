
import logging

logger = logging.getLogger(__name__)


class WebDataLabSpiderMiddleware:
    """Spider middleware: логирование исключений обработки ответов.

    Сигнатуры соответствуют Scrapy 2.20 (без устаревшего аргумента spider).
    """

    def process_spider_input(self, response):
        return None

    async def process_spider_output(self, response, result):
        async for item_or_request in result:
            yield item_or_request

    def process_spider_exception(self, response, exception):
        url = getattr(response, "url", "<no response>")
        logger.error("Spider exception on %s: %s", url, exception)

        return None


class WebDataLabDownloaderMiddleware:
    """Downloader middleware: логирование проблемных HTTP-статусов."""

    def __init__(self, stats=None):
        self.stats = stats

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler.stats)

    def process_request(self, request):
        return None

    def process_response(self, request, response):
        if response.status in (429, 503):
            logger.warning("HTTP %s: %s", response.status, response.url)

            if self.stats is not None:
                self.stats.inc_value(f"http_status/{response.status}")

        return response

    def process_exception(self, request, exception):
        logger.error("Request exception: %s: %s", request.url, exception)

        return None
