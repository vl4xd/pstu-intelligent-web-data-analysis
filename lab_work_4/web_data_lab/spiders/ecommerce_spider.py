
import re
from datetime import datetime, timezone

import scrapy
from scrapy.exceptions import CloseSpider
from scrapy_playwright.page import PageMethod

from web_data_lab.items import ProductItem
from web_data_lab.loaders.item_loaders import ProductItemLoader
from web_data_lab.utils.text_cleaner import normalize_key

PRODUCT_ID_RE = re.compile(r"/products/(\d+)")
PRICE_RE = re.compile(r"(\d[\d\s\u00a0.,]*)\s*€")
RATING_RE = re.compile(r"(\d[.,]?\d*)")

# Отключаем ленивую загрузку, иначе часть картинок остаётся data:-заглушкой
ENABLE_EAGER_IMAGES = """
() => {
    document.querySelectorAll('img').forEach(img => {
        img.loading = 'eager';
    });
}
"""

# Плавный скролл: браузер успевает подгрузить картинки всех карточек
SCROLL_THROUGH_PAGE = """
async () => {
    const step = Math.max(400, Math.floor(window.innerHeight * 0.7));

    for (let y = 0; y < document.body.scrollHeight; y += step) {
        window.scrollTo(0, y);
        await new Promise(resolve => setTimeout(resolve, 120));
    }

    window.scrollTo(0, 0);
    await new Promise(resolve => setTimeout(resolve, 300));
}
"""


class EcommerceSpider(scrapy.Spider):
    """
    Паук для сбора товаров с Oxylabs Scraping Sandbox.

    Источник: https://sandbox.oxylabs.io/products
    Тип сайта: SPA (React / Next.js), рендеринг через Playwright.
    Каталог: 3000 товаров, 32 карточки на страницу.
    """

    name = "ecommerce"
    allowed_domains = ["sandbox.oxylabs.io"]

    base_url = "https://sandbox.oxylabs.io"
    catalog_path = "/products"

    # В каталоге 94 страницы; ограничение спасает от бесконечного обхода
    max_pages = 100

    def __init__(
        self,
        keywords=None,
        limit=100,
        category="",
        stores="",
        *args,
        **kwargs
    ):
        super().__init__(*args, **kwargs)

        self.keywords = [
            word.strip().casefold()
            for word in (keywords or "").split(",")
            if word.strip()
        ]

        self.limit = int(limit)

        self.category = (category or "").strip().strip("/")

        self.stores = [
            store.strip()
            for store in (stores or "").split(",")
            if store.strip()
        ]

        self.collected_count = 0
        self.seen_ids = set()
        self.seen_titles = set()
        self.failed_requests = 0

    async def start(self):
        if self.stores:
            self.logger.warning(
                "У источника один каталог (Oxylabs Sandbox), "
                "аргумент --stores=%s игнорируется",
                ",".join(self.stores),
            )

        yield self.catalog_request(page=1)

    def catalog_request(self, page: int) -> scrapy.Request:
        if self.category:
            base_url = (
                f"{self.base_url}/products/category/{self.category}"
            )
        else:
            base_url = f"{self.base_url}{self.catalog_path}"

        url = base_url if page <= 1 else f"{base_url}?page={page}"

        return scrapy.Request(
            url=url,
            callback=self.parse_catalog,
            errback=self.parse_error,
            cb_kwargs={"page": page},
            meta={
                "playwright": True,
                "playwright_page_methods": [
                    PageMethod(
                        "wait_for_selector",
                        ".product-card",
                        timeout=30_000,
                    ),
                    PageMethod("evaluate", ENABLE_EAGER_IMAGES),
                    PageMethod("evaluate", SCROLL_THROUGH_PAGE),
                    PageMethod("wait_for_timeout", 800),
                ],
            },
        )

    def parse_catalog(self, response, page=1):
        self.logger.info("Processing catalog page %s: %s", page, response.url)

        cards = response.css(".product-card")

        self.logger.info("Loaded product cards: %s", len(cards))

        if not cards:
            self.logger.warning(
                "No product cards on page %s (%s)", page, response.url
            )
            return

        for card in cards:
            if self.collected_count >= self.limit:
                break

            item = self.build_item(card, response)

            if item is None:
                continue

            title = item.get("title", "")

            if self.keywords:
                haystack = (
                    f"{title} {item.get('category', '')}"
                ).casefold()

                if not any(
                    keyword in haystack
                    for keyword in self.keywords
                ):
                    continue

            title_key = normalize_key(title)

            if title_key in self.seen_titles:
                self.logger.debug("Duplicate title skipped: %s", title)
                continue

            self.seen_titles.add(title_key)
            self.seen_ids.add(item.get("product_id"))
            self.collected_count += 1

            self.logger.info(
                "Collected %s/%s: %s",
                self.collected_count,
                self.limit,
                title,
            )

            yield item

        if (
            self.collected_count < self.limit
            and page < self.max_pages
        ):
            yield self.catalog_request(page=page + 1)

    def build_item(self, card, response):
        title = card.css("h4.title::text").get()

        if not title:
            return None

        href = (
            card.css("a.card-header::attr(href)").get()
            or card.css("a[href^='/products/']::attr(href)").get()
        )

        if not href:
            return None

        match = PRODUCT_ID_RE.search(href)

        if not match:
            return None

        product_id = match.group(1)
        product_url = response.urljoin(href)

        if product_id in self.seen_ids:
            return None

        loader = ProductItemLoader(
            item=ProductItem(),
            selector=card,
        )

        loader.add_value("title", title)
        loader.add_value("url", product_url)
        loader.add_value("product_id", product_id)
        loader.add_value("source", "Oxylabs Sandbox")
        loader.add_css("category", "p.category span::text")
        loader.add_css("description", "p.description::text")
        loader.add_value("currency", "EUR")

        image = self.extract_image(card, response)
        if image:
            loader.add_value("image", image)

        price = self.extract_price(card)
        if price is not None:
            loader.add_value("price", price)

        availability = self.extract_availability(card)
        if availability:
            loader.add_value("availability", availability)

        rating = self.extract_rating(card)
        if rating is not None:
            loader.add_value("rating", rating)

        loader.add_value(
            "collected_at",
            datetime.now(timezone.utc).isoformat(),
        )

        item = loader.load_item()

        # Резервный вариант описания, если текст лежит не в <p>
        if not item.get("description"):
            description = " ".join(
                text.strip()
                for text in card.css(".description ::text").getall()
                if text.strip()
            )

            if description:
                item["description"] = description

        image = item.get("image")

        if image:
            item["image"] = response.urljoin(image)

        return item

    @staticmethod
    def extract_image(card, response):
        """Берёт реальный URL картинки, а не data:-заглушку ленивой загрузки."""
        src = card.css("img.image::attr(src)").get()

        if src and not src.startswith("data:"):
            return response.urljoin(src)

        srcset = card.css("img.image::attr(srcset)").get()

        if srcset:
            for candidate in srcset.split(","):
                url = candidate.strip().split(" ")[0]

                if url and not url.startswith("data:"):
                    return response.urljoin(url)

        return ""

    @staticmethod
    def extract_price(card):
        texts = [
            text.strip()
            for text in card.css(".price-wrapper ::text").getall()
            if text.strip()
        ]

        if not texts:
            texts = [
                text.strip()
                for text in card.css(".price-wrapper::text").getall()
                if text.strip()
            ]

        for text in texts:
            parsed = EcommerceSpider.parse_price_text(text)

            if parsed is not None:
                return parsed

        return None

    @staticmethod
    def parse_price_text(text):
        match = PRICE_RE.search(text)

        if not match:
            return None

        raw = match.group(1).replace(" ", "").replace("\u00a0", "")

        if "," in raw and "." in raw:
            raw = raw.replace(".", "").replace(",", ".")
        elif "," in raw:
            raw = raw.replace(",", ".")

        try:
            return float(raw)
        except ValueError:
            return None

    @staticmethod
    def extract_availability(card):
        for selector in (".in-stock::text", ".out-of-stock::text"):
            value = card.css(selector).get()

            if value and value.strip():
                return value.strip()

        return ""

    @staticmethod
    def extract_rating(card):
        value = (
            card.css(".rating::attr(aria-label)").get()
            or card.css(".rating::text").get()
        )

        if not value:
            return None

        match = RATING_RE.search(value)

        if not match:
            return None

        try:
            return float(match.group(1).replace(",", "."))
        except ValueError:
            return None

    def parse_error(self, failure):
        self.failed_requests += 1

        self.logger.error("Playwright request failed: %s", failure)

        if self.collected_count == 0:
            raise CloseSpider("catalog request failed")
