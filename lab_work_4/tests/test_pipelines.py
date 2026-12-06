import pytest
from scrapy.exceptions import DropItem

from web_data_lab.pipelines import (
    CleaningPipeline,
    DuplicationPipeline,
    ValidationPipeline,
)


class FakeStats:
    def __init__(self):
        self.values = {}

    def inc_value(self, key, count=1):
        self.values[key] = self.values.get(key, 0) + count


def test_cleaning_pipeline_keeps_case_and_fills_search_text():
    pipeline = CleaningPipeline()
    item = {
        "title": "  ПНИПУ   Новости  ",
        "summary": " Текст   статьи ",
        "description": " Описание ",
        "url": "https://example.com",
    }

    result = pipeline.process_item(item)

    assert result["title"] == "ПНИПУ Новости"
    assert result["summary"] == "Текст статьи"
    assert result["description"] == "Описание"
    assert result["search_text"] == "пнипу новости текст статьи описание"


def test_cleaning_pipeline_handles_missing_fields():
    pipeline = CleaningPipeline()

    result = pipeline.process_item({"url": "https://example.com"})

    assert "search_text" not in result


def test_duplication_pipeline_accepts_unique_item():
    pipeline = DuplicationPipeline()
    item = {
        "title": "Test",
        "url": "https://example.com/1",
    }

    assert pipeline.process_item(item) is item


def test_duplication_pipeline_ignores_url_fragment():
    pipeline = DuplicationPipeline()

    pipeline.process_item(
        {"title": "Test", "url": "https://example.com/1"}
    )

    with pytest.raises(DropItem):
        pipeline.process_item(
            {"title": "Test", "url": "https://example.com/1#product-1"}
        )


def test_duplication_pipeline_rejects_duplicate_title():
    pipeline = DuplicationPipeline()

    pipeline.process_item(
        {"title": "Sauce Labs Fleece Jacket", "url": "https://example.com/1"}
    )

    with pytest.raises(DropItem):
        pipeline.process_item(
            {
                "title": "  sauce labs   fleece jacket ",
                "url": "https://example.com/2",
            }
        )


def test_duplication_pipeline_rejects_duplicate_product_id():
    pipeline = DuplicationPipeline()

    pipeline.process_item(
        {
            "title": "First title",
            "url": "https://example.com/1",
            "product_id": "42",
        }
    )

    with pytest.raises(DropItem):
        pipeline.process_item(
            {
                "title": "Another title",
                "url": "https://example.com/2",
                "product_id": 42,
            }
        )


def test_duplication_pipeline_rejects_same_content():
    pipeline = DuplicationPipeline()

    pipeline.process_item(
        {
            "title": "Product",
            "url": "https://example.com/1",
            "price": 10,
            "image": "https://example.com/a.jpg",
        }
    )

    with pytest.raises(DropItem):
        pipeline.process_item(
            {
                "title": "Product",
                "url": "https://example.com/2",
                "price": 10,
                "image": "https://example.com/a.jpg",
            }
        )


def test_duplication_pipeline_allows_different_products():
    pipeline = DuplicationPipeline()

    pipeline.process_item(
        {
            "title": "Product A",
            "url": "https://example.com/1",
            "product_id": 1,
        }
    )

    result = pipeline.process_item(
        {
            "title": "Product B",
            "url": "https://example.com/2",
            "product_id": 2,
        }
    )

    assert result["product_id"] == 2


def test_duplication_pipeline_passes_item_without_keys():
    pipeline = DuplicationPipeline()

    assert pipeline.process_item({"source": "Habr"}) == {"source": "Habr"}


def test_duplication_pipeline_counts_dropped_items():
    stats = FakeStats()
    pipeline = DuplicationPipeline(stats=stats)
    item = {"title": "Test", "url": "https://example.com/1"}

    pipeline.process_item(item)

    with pytest.raises(DropItem):
        pipeline.process_item(item)

    assert stats.values["duplicates/dropped"] == 1


def test_validation_pipeline_accepts_valid_item():
    pipeline = ValidationPipeline()
    item = {
        "title": "Test",
        "url": "https://example.com",
    }

    assert pipeline.process_item(item) is item


def test_validation_pipeline_rejects_item_without_title():
    pipeline = ValidationPipeline()

    with pytest.raises(DropItem):
        pipeline.process_item(
            {"title": "", "url": "https://example.com"}
        )


def test_validation_pipeline_rejects_whitespace_title():
    pipeline = ValidationPipeline()

    with pytest.raises(DropItem):
        pipeline.process_item(
            {"title": "   ", "url": "https://example.com"}
        )


def test_validation_pipeline_rejects_item_without_url():
    pipeline = ValidationPipeline()

    with pytest.raises(DropItem):
        pipeline.process_item({"title": "Test"})
