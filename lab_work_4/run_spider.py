
"""CLI-запуск пауков проекта.

Примеры:
    python run_spider.py --spider news --limit 100
    python run_spider.py --spider ecommerce --category nintendo --limit 100
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from scrapy import signals
from scrapy.crawler import CrawlerProcess
from scrapy.utils.project import get_project_settings

from web_data_lab.spiders.ecommerce_spider import EcommerceSpider
from web_data_lab.spiders.news_spider import NewsSpider

SPIDERS = {
    "news": NewsSpider,
    "ecommerce": EcommerceSpider,
}

DEFAULT_EXPORT_DIR = Path("data/exports")
SUPPORTED_FORMATS = {
    ".json": "json",
    ".csv": "csv",
}


class CrawlStats:
    """Счётчики записей и ошибок для итогового кода возврата."""

    def __init__(self):
        self.items = 0
        self.errors = 0

    def item_scraped(self, item, response, spider):
        self.items += 1

    def spider_error(self, failure, response, spider):
        self.errors += 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Web Data Lab - запуск пауков Scrapy"
    )

    parser.add_argument(
        "--spider",
        choices=sorted(SPIDERS),
        required=True,
        help="Паук для запуска: news или ecommerce",
    )

    parser.add_argument(
        "--keywords",
        default="",
        help="Ключевые слова через запятую",
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Сколько уникальных записей собрать (по умолчанию 100)",
    )

    parser.add_argument(
        "--days",
        type=int,
        default=None,
        help="Новости не старше N дней (только для news)",
    )

    parser.add_argument(
        "--category",
        default="",
        help="Категория каталога (только для ecommerce)",
    )

    parser.add_argument(
        "--stores",
        default="",
        help="Магазины через запятую (у ecommerce один источник, аргумент для совместимости)",
    )

    parser.add_argument(
        "--output",
        default=None,
        help=(
            "Путь к одному выходному файлу (.json или .csv). "
            "По умолчанию пишутся оба файла в data/exports/"
        ),
    )

    return parser


def parse_args(argv=None) -> argparse.Namespace:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.limit <= 0:
        parser.error("--limit должен быть положительным числом")

    if args.output is not None:
        suffix = Path(args.output).suffix.lower()
        if suffix not in SUPPORTED_FORMATS:
            parser.error("--output должен иметь расширение .json или .csv")

    return args


def build_feeds(
    output: str | None,
    spider_name: str,
    export_dir: Path = DEFAULT_EXPORT_DIR,
) -> dict[str, dict]:
    """Один файл --output или пара JSON+CSV по умолчанию."""
    feed_options = {
        "encoding": "utf-8",
        "mode": "overwrite",
        "store_empty": False,
    }

    if output is not None:
        path = Path(output)

        return {
            str(path): {
                **feed_options,
                "format": SUPPORTED_FORMATS[path.suffix.lower()],
            }
        }

    return {
        str(export_dir / f"{spider_name}_final{extension}"): {
            **feed_options,
            "format": export_format,
        }
        for extension, export_format in SUPPORTED_FORMATS.items()
    }


def prepare_feeds(feeds: dict[str, dict]) -> None:
    """Создаёт каталоги и удаляет старые файлы, чтобы ошибка не маскировалась старыми данными."""
    for raw_path in feeds:
        path = Path(raw_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        if path.exists():
            path.unlink()


def export_problems(feeds: dict[str, dict]) -> list[str]:
    problems = []

    for raw_path in feeds:
        path = Path(raw_path)

        if not path.exists():
            problems.append(f"{path}: файл не создан (нет данных)")
        elif path.stat().st_size == 0:
            problems.append(f"{path}: пустой файл")

    return problems


def resolve_exit_code(items: int, problems: list[str]) -> int:
    """Ненулевой код, если данных нет или файлы не созданы.

    Отдельные ошибки страниц не валят запуск, когда данные собраны,
    но падение с нулём записей больше не выглядит успешным запуском.
    """
    if problems:
        return 1

    return 0 if items > 0 else 1


def main(argv=None) -> int:
    args = parse_args(argv)

    spider_name = args.spider
    spider_class = SPIDERS[spider_name]

    if args.days is not None and spider_name != "news":
        print("Предупреждение: --days учитывается только для --spider news", file=sys.stderr)

    if args.stores and spider_name != "ecommerce":
        print("Предупреждение: --stores учитывается только для --spider ecommerce", file=sys.stderr)

    feeds = build_feeds(args.output, spider_name)
    prepare_feeds(feeds)

    Path("logs").mkdir(parents=True, exist_ok=True)

    settings = get_project_settings()
    settings.set("FEEDS", feeds)

    crawl_stats = CrawlStats()
    process = CrawlerProcess(settings)
    crawler = process.create_crawler(spider_class)
    crawler.signals.connect(crawl_stats.item_scraped, signal=signals.item_scraped)
    crawler.signals.connect(crawl_stats.spider_error, signal=signals.spider_error)

    spider_kwargs = {
        "keywords": args.keywords,
        "limit": args.limit,
    }

    if spider_name == "news":
        spider_kwargs["days"] = args.days
    else:
        spider_kwargs["category"] = args.category
        spider_kwargs["stores"] = args.stores

    process.crawl(crawler, **spider_kwargs)

    try:
        process.start()
    except Exception as exc:  # noqa: BLE001
        print(f"Критическая ошибка запуска паука: {exc}", file=sys.stderr)
        return 1

    problems = export_problems(feeds)
    exit_code = resolve_exit_code(crawl_stats.items, problems)

    if crawl_stats.errors:
        print(
            f"Ошибок в пауке: {crawl_stats.errors} (см. logs/scrapy.log)",
            file=sys.stderr,
        )

    if crawl_stats.items == 0:
        print(
            "Паук не собрал ни одной записи: проверьте доступность сайта и логи.",
            file=sys.stderr,
        )

    for problem in problems:
        print(f"Проблема с экспортом: {problem}", file=sys.stderr)

    if exit_code == 0:
        print(f"Готово: собрано уникальных записей — {crawl_stats.items}")
        for raw_path in feeds:
            print(f"  {raw_path}")
    else:
        print("Запуск завершён с ошибкой.", file=sys.stderr)

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
