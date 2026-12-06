"""Проверка качества итоговых выгрузок data/exports/*_final.json."""

from __future__ import annotations

import json
import statistics
from collections import Counter
from pathlib import Path

EXPORT_DIR = Path("data/exports")


def load(name: str) -> list[dict]:
    path = EXPORT_DIR / f"{name}_final.json"

    with path.open(encoding="utf-8") as file:
        return json.load(file)


def duplicates(values: list[str]) -> dict[str, int]:
    return {
        value: count
        for value, count in Counter(values).items()
        if count > 1
    }


def report_news(records: list[dict]) -> dict:
    titles = [record.get("title", "") for record in records]
    urls = [record.get("url", "") for record in records]
    summaries = [record.get("summary", "") for record in records]

    return {
        "records": len(records),
        "unique_titles": len(set(titles)),
        "unique_urls": len(set(urls)),
        "duplicate_titles": duplicates(titles),
        "empty_summary": sum(1 for value in summaries if not value.strip()),
        "summary_ends_with_dots": sum(
            1 for value in summaries if value.strip().endswith("...")
        ),
        "authors": len({record.get("author") for record in records}),
        "lowercased_titles": sum(
            1 for title in titles if title and title == title.lower()
        ),
    }


def report_products(records: list[dict]) -> dict:
    titles = [record.get("title", "") for record in records]
    urls = [record.get("url", "") for record in records]
    ids = [record.get("product_id", "") for record in records]
    descriptions = [record.get("description", "") for record in records]
    images = [record.get("image", "") for record in records]
    prices = [
        record.get("price")
        for record in records
        if isinstance(record.get("price"), (int, float))
    ]

    return {
        "records": len(records),
        "unique_titles": len(set(titles)),
        "unique_urls": len(set(urls)),
        "unique_product_ids": len(set(ids)),
        "unique_images": len(set(images)),
        "placeholder_images": sum(
            1 for value in images if value.startswith("data:")
        ),
        "empty_images": sum(1 for value in images if not value.strip()),
        "unique_title_image": len(set(zip(titles, images))),
        "unique_title_price": len(set(zip(titles, prices))),
        "duplicate_titles": duplicates(titles),
        "empty_description": sum(
            1 for value in descriptions if not value.strip()
        ),
        "description_ends_with_dots": sum(
            1 for value in descriptions if value.strip().endswith("...")
        ),
        "average_description_length": round(
            statistics.mean(len(value) for value in descriptions), 1
        )
        if descriptions
        else 0,
        "images": dict(Counter(images).most_common(10)),
        "price_min": min(prices) if prices else None,
        "price_max": max(prices) if prices else None,
        "price_avg": round(statistics.mean(prices), 2) if prices else None,
        "availability": dict(
            Counter(record.get("availability", "") for record in records)
        ),
        "categories": dict(
            Counter(record.get("category", "") for record in records).most_common(5)
        ),
        "lowercased_titles": sum(
            1 for title in titles if title and title == title.lower()
        ),
    }


def main() -> int:
    news = load("news")
    products = load("ecommerce")

    report = {
        "news": report_news(news),
        "ecommerce": report_products(products),
        "total": {
            "records": len(news) + len(products),
            "unique_titles": len({record["title"] for record in news + products}),
        },
    }

    text = json.dumps(report, ensure_ascii=False, indent=2)
    Path("tools").mkdir(exist_ok=True)
    Path("tools/dataset_report.json").write_text(text + "\n", encoding="utf-8")

    print(text)
    print("\nСохранено: tools/dataset_report.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
