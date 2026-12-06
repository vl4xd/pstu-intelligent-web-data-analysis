"""Собирает 300 товаров с реальными отзывами (Perekrestok) в data/reviews.csv.

Источник: HuggingFace dataset lapki/perekrestok-reviews (642 тыс. отзывов).
Файл читается потоком и обрывается, как только набрано 300 уникальных товаров,
поэтому скачивать все 600 МБ и зависеть от rate limit не нужно.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import requests

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
OUTPUT_PATH = DATA_DIR / "reviews.csv"

DATASET_URL = (
    "https://huggingface.co/datasets/lapki/perekrestok-reviews/"
    "resolve/main/perekrestok.jsonl"
)
TARGET_PRODUCTS = 300
MIN_REVIEW_LENGTH = 40
MAX_REVIEWS_PER_PRODUCT = 5
COLUMNS = [
    "product_id",
    "product_name",
    "product_category",
    "review_count",
    "rating",
    "review_text",
]


def add_review(products: dict[str, dict], row: dict) -> None:
    product_id = str(row.get("product_id") or "").strip()
    product_name = (row.get("product_name") or "").strip()
    text = (row.get("review_text") or "").strip()

    if not product_id or not product_name or len(text) < MIN_REVIEW_LENGTH:
        return

    product = products.setdefault(
        product_id,
        {
            "product_id": product_id,
            "product_name": product_name,
            "product_category": (row.get("product_category") or "").strip(),
            "reviews": [],
            "ratings": [],
        },
    )

    if len(product["reviews"]) >= MAX_REVIEWS_PER_PRODUCT:
        return

    product["reviews"].append(text)

    rating = row.get("rating")
    if isinstance(rating, (int, float)):
        product["ratings"].append(float(rating))


def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    products: dict[str, dict] = {}
    lines_read = 0

    print(f"Читаю поток {DATASET_URL}")

    try:
        with requests.get(DATASET_URL, stream=True, timeout=180) as response:
            response.raise_for_status()

            for line in response.iter_lines(decode_unicode=True):
                if len(products) >= TARGET_PRODUCTS:
                    break

                if not line:
                    continue

                lines_read += 1

                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue

                add_review(products, row)

                if lines_read % 2_000 == 0:
                    print(
                        f"  строк: {lines_read}, "
                        f"товаров: {len(products)}"
                    )
    except requests.RequestException as exc:
        print(f"Ошибка загрузки: {exc}", file=sys.stderr)
        return 1

    if len(products) < TARGET_PRODUCTS:
        print(
            f"Не удалось собрать {TARGET_PRODUCTS} товаров "
            f"(получено {len(products)} из {lines_read} строк).",
            file=sys.stderr,
        )
        return 1

    records = []

    for product in list(products.values())[:TARGET_PRODUCTS]:
        ratings = product["ratings"]
        records.append(
            {
                "product_id": product["product_id"],
                "product_name": product["product_name"],
                "product_category": product["product_category"],
                "review_count": len(product["reviews"]),
                "rating": round(sum(ratings) / len(ratings), 2) if ratings else "",
                "review_text": " ".join(product["reviews"]),
            }
        )

    dataframe = pd.DataFrame(records, columns=COLUMNS)
    dataframe.to_csv(OUTPUT_PATH, index=False, encoding="utf-8")

    print(f"Сохранено: {OUTPUT_PATH}")
    print(f"Товаров: {len(dataframe)}")
    print(
        "Среднее число отзывов на товар: "
        f"{dataframe['review_count'].mean():.1f}"
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
