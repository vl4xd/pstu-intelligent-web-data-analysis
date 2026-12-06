
import hashlib
import logging
from urllib.parse import urlsplit, urlunsplit

from itemadapter import ItemAdapter
from scrapy.exceptions import DropItem

from web_data_lab.utils.text_cleaner import (
    build_search_text,
    clean_text,
    normalize_key,
)

logger = logging.getLogger(__name__)


def normalize_url(value: str) -> str:
    """Убирает фрагмент (#...) и завершающий слэш, чтобы URL сравнивались корректно."""
    if not isinstance(value, str) or not value.strip():
        return ""

    parts = urlsplit(value.strip())
    path = parts.path.rstrip("/")

    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def content_hash(*parts) -> str:
    """Хэш содержимого карточки — запасной идентификатор товара."""
    payload = "|".join(str(part or "") for part in parts)

    return hashlib.sha1(payload.encode("utf-8")).hexdigest()  # noqa: S324


class CleaningPipeline:
    """ftfy + strip + схлопывание пробелов. Регистр читаемых полей сохраняется."""

    def process_item(self, item):
        adapter = ItemAdapter(item)

        for field in ("title", "summary", "description"):
            if adapter.get(field):
                adapter[field] = clean_text(adapter[field])

        search_text = build_search_text(
            adapter.get("title", ""),
            adapter.get("summary", ""),
            adapter.get("description", ""),
            adapter.get("category", ""),
        )

        if search_text:
            adapter["search_text"] = search_text

        return item


class DuplicationPipeline:
    """
    Дедупликация по реальным признакам записи:
    URL без фрагмента, product_id (артикул), хэш содержимого и название.
    """

    def __init__(self, stats=None):
        self.stats = stats
        self.seen_urls = set()
        self.seen_identities = set()
        self.seen_fingerprints = set()
        self.seen_titles = set()

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler.stats)

    def _drop(self, reason: str, value: str):
        if self.stats is not None:
            self.stats.inc_value("duplicates/dropped")

        logger.info("Duplicate skipped (%s): %s", reason, value)
        raise DropItem(f"Duplicate {reason}: {value}")

    def process_item(self, item):
        adapter = ItemAdapter(item)

        url = normalize_url(adapter.get("url", ""))
        if url:
            if url in self.seen_urls:
                self._drop("url", url)
            self.seen_urls.add(url)

        title_key = normalize_key(adapter.get("title", ""))

        product_id = adapter.get("product_id")
        identity = str(product_id) if product_id not in (None, "") else ""

        if identity:
            if identity in self.seen_identities:
                self._drop("product_id", identity)
            self.seen_identities.add(identity)

        if title_key:
            fingerprint = content_hash(
                title_key,
                adapter.get("price"),
                adapter.get("image"),
            )

            if fingerprint in self.seen_fingerprints:
                self._drop("content hash", fingerprint)
            self.seen_fingerprints.add(fingerprint)

            if title_key in self.seen_titles:
                self._drop("title", title_key)
            self.seen_titles.add(title_key)

        return item


class ValidationPipeline:
    """Проверяет наличие обязательных полей и отбрасывает пустые записи."""

    required_fields = ("title", "url")

    def process_item(self, item):
        adapter = ItemAdapter(item)

        for field in self.required_fields:
            value = adapter.get(field)

            if not isinstance(value, str) or not value.strip():
                logger.warning(
                    "ValidationPipeline: invalid item, missing %s", field
                )
                raise DropItem(f"Missing required field: {field}")

        return item
