from web_data_lab.items import NewsItem, ProductItem


def test_news_item_fields():
    item = NewsItem()

    expected_fields = {
        "title",
        "url",
        "source",
        "author",
        "published_at",
        "summary",
        "collected_at",
        "search_text",
    }

    assert set(item.fields.keys()) == expected_fields


def test_product_item_fields():
    item = ProductItem()

    expected_fields = {
        "title",
        "url",
        "product_id",
        "source",
        "category",
        "price",
        "currency",
        "rating",
        "availability",
        "description",
        "image",
        "collected_at",
        "search_text",
    }

    assert set(item.fields.keys()) == expected_fields
