"""Пересборка graph.html и graph.dot из сохранённого wikimedia.json.

Нужна, если файлы графа были перезаписаны (например, пробным запуском
с другим --output) и повторять шестиминутный сбор не хочется.

Использование:
    python rebuild.py output/wikimedia.json
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from graph import GraphError, build_graph
from models.article import Article
from storage import StorageError, load_dataset


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rebuild.py",
        description="Пересобрать graph.html и graph.dot из wikimedia.json",
    )

    parser.add_argument(
        "input",
        nargs="?",
        default="output/wikimedia.json",
        help="Путь к сохранённому wikimedia.json",
    )

    parser.add_argument(
        "--output-dir",
        default=None,
        help="Каталог для graph.html/graph.dot (по умолчанию — рядом с JSON)",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError, OSError):
        pass

    args = build_parser().parse_args(argv)

    try:
        dataset = load_dataset(args.input)
    except StorageError as error:
        print(f"[ОШИБКА] {error}")
        return 1

    articles: list[Article] = []

    for index, raw in enumerate(dataset.get("articles") or []):
        try:
            articles.append(Article(**raw))
        except TypeError as error:
            print(f"[ОШИБКА] Статья #{index}: {error}")
            return 1

    base_dir = Path(args.output_dir) if args.output_dir else Path(args.input).parent

    try:
        stats, _ = build_graph(articles, base_dir=base_dir)
    except GraphError as error:
        print(f"[ОШИБКА] {error}")
        return 1

    print(
        f"[ГОТОВО] Граф пересобран: {stats.nodes} узлов, "
        f"{stats.edges} связей, каталог {base_dir.resolve()}"
    )

    return 0


if __name__ == "__main__":
    sys.exit(main())
