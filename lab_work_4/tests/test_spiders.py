
from datetime import datetime, timezone

from scrapy.http import HtmlResponse

from web_data_lab.items import ProductItem
from web_data_lab.spiders.ecommerce_spider import EcommerceSpider
from web_data_lab.spiders.news_spider import NewsSpider


def make_response(html, url="https://habr.com/ru/articles/", page=1):
    if page > 1:
        url = f"https://habr.com/ru/articles/page{page}/"

    return HtmlResponse(
        url=url,
        body=html,
        encoding="utf-8",
    )


ARTICLE = """
<article class="tm-articles-list__item">
  <h2 class="tm-title">
    <a href="/ru/articles/123/">
      <span>{title}</span>
    </a>
  </h2>
  <a class="tm-user-info__username">Test Author</a>
  <time datetime="{published}"></time>
  <div class="article-formatted-body">
    <p>{summary}</p>
  </div>
</article>
"""


def article(title, summary="Summary", published="2026-11-21T10:00:00+00:00"):
    return ARTICLE.format(
        title=title,
        summary=summary,
        published=published,
    )


def html_with(*articles):
    return "<html><body>" + "".join(articles) + "</body></html>"


def test_news_spider_parses_article_and_keeps_case():
    spider = NewsSpider(limit=1)
    response = make_response(html_with(article("ПНИПУ и магистратура")))

    items = list(spider.parse(response))

    assert len(items) == 1
    assert items[0]["title"] == "ПНИПУ и магистратура"
    assert items[0]["url"] == "https://habr.com/ru/articles/123/"
    assert items[0]["source"] == "Habr"
    assert items[0]["published_at"] == "2026-11-21T10:00:00+00:00"


def test_news_spider_skips_duplicate_url():
    spider = NewsSpider(limit=10)
    response = make_response(html_with(article("First"), article("Second")))

    items = list(spider.parse(response))

    assert len(items) == 1


def test_news_spider_filters_by_keywords_in_summary():
    spider = NewsSpider(limit=10, keywords="python")
    response = make_response(
        html_with(
            article("Python news", summary="About Python"),
            article("Java news", summary="About Java"),
        )
    )

    items = list(spider.parse(response))

    assert [item["title"] for item in items] == ["Python news"]


def test_news_spider_filters_old_articles_with_days():
    spider = NewsSpider(limit=10, days=7)
    fresh = datetime.now(timezone.utc).isoformat()
    response = make_response(
        html_with(
            article("Fresh news", published=fresh),
            article("Old news", published="2020-01-01T00:00:00+00:00"),
        )
    )

    items = list(spider.parse(response))

    assert [item["title"] for item in items] == ["Fresh news"]


def test_news_spider_stops_at_limit():
    spider = NewsSpider(limit=1)
    response = make_response(html_with(article("First"), article("Second")))

    results = list(spider.parse(response))

    assert len(results) == 1
    assert results[0]["title"] == "First"


def test_news_spider_follows_next_page():
    spider = NewsSpider(limit=10)
    html = html_with(article("First")) + (
        '<a id="pagination-next-page" href="/ru/articles/page2/">Next</a>'
    )

    results = list(spider.parse(make_response(html)))
    requests = [result for result in results if hasattr(result, "url")]

    assert len(requests) == 1
    assert requests[0].url == "https://habr.com/ru/articles/page2/"


CARD = """
<div class="product-card css-card">
  <a href="/products/{product_id}" class="card-header css-header">
    <img class="image" src="{image}" alt="{title}">
    <h4 class="title css-title">{title}</h4>
  </a>
  <p class="category css-category">{genres}</p>
  <div class="rating css-rating"></div>
  <p class="description css-description">{description}</p>
  <div class="price-wrapper css-price">{price}</div>
  {availability}
</div>
"""


def product_card(
    title,
    product_id=1,
    genres=("Action", " Adventure"),
    price="91,99 €",
    availability="In stock",
    description="Product description",
    image="/assets/action.svg",
):
    genre_html = "".join(
        f'<span class="css-genre">{genre}</span>' for genre in genres
    )
    availability_html = (
        f'<div class="in-stock css-stock">{availability}</div>'
        if availability
        else ""
    )

    return CARD.format(
        title=title,
        product_id=product_id,
        genres=genre_html,
        price=price,
        availability=availability_html,
        description=description,
        image=image,
    )


def catalog_response(*cards, page=1):
    html = "<html><body>" + "".join(cards) + "</body></html>"

    return HtmlResponse(
        url=f"https://sandbox.oxylabs.io/products?page={page}",
        body=html,
        encoding="utf-8",
    )


def test_ecommerce_spider_parses_product_card():
    spider = EcommerceSpider(limit=1)
    response = catalog_response(product_card("The Legend of Zelda"))

    items = list(spider.parse_catalog(response))

    assert len(items) == 1

    item = items[0]

    assert item["title"] == "The Legend of Zelda"
    assert item["url"] == "https://sandbox.oxylabs.io/products/1"
    assert item["product_id"] == "1"
    assert item["source"] == "Oxylabs Sandbox"
    assert item["category"] == "Action, Adventure"
    assert item["price"] == 91.99
    assert item["currency"] == "EUR"
    assert item["availability"] == "In stock"
    assert item["description"] == "Product description"
    assert item["image"] == "https://sandbox.oxylabs.io/assets/action.svg"


def test_ecommerce_spider_detects_out_of_stock():
    spider = EcommerceSpider(limit=1)
    card = product_card("Sold out", availability="")
    card = card.replace(
        '<div class="rating css-rating"></div>',
        '<div class="out-of-stock css-stock">Out of Stock</div>',
    )

    items = list(spider.parse_catalog(catalog_response(card)))

    assert items[0]["availability"] == "Out of Stock"


def test_ecommerce_spider_skips_duplicate_cards():
    spider = EcommerceSpider(limit=10)
    response = catalog_response(
        product_card("Same product", product_id=1),
        product_card("Same product", product_id=1),
        product_card("Same product", product_id=2),
    )

    results = list(spider.parse_catalog(response))
    items = [result for result in results if isinstance(result, ProductItem)]

    assert len(items) == 1


def test_ecommerce_spider_skips_seen_product_id_on_next_page():
    spider = EcommerceSpider(limit=10)

    first = [
        result
        for result in spider.parse_catalog(
            catalog_response(product_card("Product", product_id=7), page=1)
        )
        if isinstance(result, ProductItem)
    ]
    second = [
        result
        for result in spider.parse_catalog(
            catalog_response(product_card("Renamed product", product_id=7), page=2)
        )
        if isinstance(result, ProductItem)
    ]

    assert len(first) == 1
    assert second == []


def test_ecommerce_spider_filters_by_keywords():
    spider = EcommerceSpider(limit=10, keywords="zelda")
    response = catalog_response(
        product_card("The Legend of Zelda", product_id=1),
        product_card("Super Mario", product_id=2),
    )

    results = list(spider.parse_catalog(response))
    items = [result for result in results if isinstance(result, ProductItem)]

    assert [item["title"] for item in items] == ["The Legend of Zelda"]


def test_ecommerce_spider_follows_next_page():
    spider = EcommerceSpider(limit=5)
    response = catalog_response(product_card("Only one"), page=1)

    results = list(spider.parse_catalog(response))
    requests = [result for result in results if hasattr(result, "url")]

    assert len(requests) == 1
    assert requests[0].url == "https://sandbox.oxylabs.io/products?page=2"


def test_ecommerce_spider_builds_category_url():
    spider = EcommerceSpider(limit=5, category="nintendo")

    request = spider.catalog_request(page=2)

    assert request.url == (
        "https://sandbox.oxylabs.io/products/category/nintendo?page=2"
    )


def test_ecommerce_spider_first_page_has_no_page_query():
    spider = EcommerceSpider(limit=5, category="nintendo")

    assert spider.catalog_request(page=1).url == (
        "https://sandbox.oxylabs.io/products/category/nintendo"
    )
    assert EcommerceSpider(limit=5).catalog_request(page=1).url == (
        "https://sandbox.oxylabs.io/products"
    )


def test_ecommerce_spider_parse_price_text():
    assert EcommerceSpider.parse_price_text("91,99 €") == 91.99
    assert EcommerceSpider.parse_price_text("1 234,56 €") == 1234.56
    assert EcommerceSpider.parse_price_text("no price") is None


def test_ecommerce_spider_uses_srcset_instead_of_lazy_placeholder():
    spider = EcommerceSpider(limit=1)
    card = product_card("Lazy product")
    card = card.replace(
        'src="/assets/action.svg"',
        'src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7" '
        'srcset="/assets/action.svg 640w, /assets/action.svg 750w"',
    )

    items = list(spider.parse_catalog(catalog_response(card)))

    assert items[0]["image"] == "https://sandbox.oxylabs.io/assets/action.svg"

