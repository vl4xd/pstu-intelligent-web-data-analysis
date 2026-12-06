"""Точка входа Wikimedia Data Collector.

Собирает статьи Википедии, изображения Commons, сущности Викиданных,
определения Викисловаря и переводы иноязычных версий, после чего
сохраняет единый JSON и строит граф в HTML и DOT.
"""

from __future__ import annotations

import argparse
import sys
import time
import webbrowser

import requests

from collectors.commons import CommonsCollector, CommonsError
from collectors.exceptions import WikimediaError
from collectors.translator import TranslationService, Translator
from collectors.wikidata import WikidataCollector
from collectors.wikipedia import WikipediaCollector
from collectors.wiktionary import WiktionaryCollector
from config import (
    DEFAULT_DELAY,
    DEFAULT_IMAGES_LIMIT,
    DEFAULT_LANGUAGE,
    DEFAULT_LIMIT,
    DEFAULT_MAX_LINKS,
    DEFAULT_SEED_LIMIT,
    DEFAULT_TRANSLATE_CHARS,
    DEFAULT_TRANSLATION_LANGUAGES,
    EXIT_FATAL,
    EXIT_OK,
    EXIT_PARTIAL,
    OutputPaths,
    resolve_contact,
)
from graph import GraphError, build_graph
from storage import StorageError, build_dataset, save_dataset
from utils import normalize_title


def parse_translate_languages(value: str) -> tuple[str, ...]:
    """Разбирает список языков вида ``en,de,fr``."""

    languages: list[str] = []

    for item in (value or "").split(","):
        code = item.strip().lower()

        if len(code) == 2 and code not in languages:
            languages.append(code)

    return tuple(languages) or DEFAULT_TRANSLATION_LANGUAGES


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="main.py",
        description=(
            "Сбор данных Wikimedia: Википедия (с автопереводом), "
            "Викиданные, Викисловарь, Wikimedia Commons, граф связей"
        ),
    )

    parser.add_argument("query", help="Запрос о предметной области")

    parser.add_argument(
        "--language",
        default=DEFAULT_LANGUAGE,
        choices=["ru", "en", "de", "fr"],
        help=f"Языковая версия Википедии (по умолчанию: {DEFAULT_LANGUAGE})",
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=f"Требуемое количество уникальных статей "
        f"(по умолчанию: {DEFAULT_LIMIT})",
    )

    parser.add_argument(
        "--images-limit",
        type=int,
        default=DEFAULT_IMAGES_LIMIT,
        help=f"Изображений на статью (по умолчанию: {DEFAULT_IMAGES_LIMIT})",
    )

    parser.add_argument(
        "--output",
        default="output/wikimedia.json",
        help=(
            "Путь к итоговому JSON. Все остальные файлы (graph.html, "
            "graph.dot, кэш) создаются в том же каталоге"
        ),
    )

    parser.add_argument(
        "--show",
        action="store_true",
        help="Открыть построенный граф в браузере",
    )

    parser.add_argument(
        "--no-translate",
        action="store_true",
        help="Не переводить иноязычные версии статей",
    )

    parser.add_argument(
        "--translate-chars",
        type=int,
        default=DEFAULT_TRANSLATE_CHARS,
        help=f"Сколько символов иноязычной статьи переводить "
        f"(по умолчанию: {DEFAULT_TRANSLATE_CHARS})",
    )

    parser.add_argument(
        "--translate-languages",
        default=",".join(DEFAULT_TRANSLATION_LANGUAGES),
        help="Языки иноязычных версий через запятую (по умолчанию: en,de,fr)",
    )

    parser.add_argument(
        "--no-wikidata",
        action="store_true",
        help="Не обращаться к Викиданным",
    )

    parser.add_argument(
        "--no-wiktionary",
        action="store_true",
        help="Не обращаться к Викисловарю",
    )

    parser.add_argument(
        "--relevance",
        choices=["soft", "strict", "off"],
        default="soft",
        help=(
            "Проверка тематической релевантности по категориям: "
            "soft — предпочитать релевантные, strict — только они, "
            "off — без проверки (по умолчанию: soft)"
        ),
    )

    parser.add_argument(
        "--seed-limit",
        type=int,
        default=DEFAULT_SEED_LIMIT,
        help=f"Сколько результатов поиска использовать как сиды "
        f"(по умолчанию: {DEFAULT_SEED_LIMIT})",
    )

    parser.add_argument(
        "--max-links",
        type=int,
        default=DEFAULT_MAX_LINKS,
        help=f"Максимум ссылок на статью, 0 — без ограничения "
        f"(по умолчанию: {DEFAULT_MAX_LINKS})",
    )

    parser.add_argument(
        "--delay",
        type=float,
        default=DEFAULT_DELAY,
        help=f"Пауза между запросами в секундах "
        f"(по умолчанию: {DEFAULT_DELAY})",
    )

    parser.add_argument(
        "--strict",
        action="store_true",
        help="Считать недобор статей или сбой источника ошибкой (код 4)",
    )

    return parser


def _validate_args(parser: argparse.ArgumentParser, args) -> None:
    if args.limit < 1:
        parser.error("--limit должен быть не меньше 1")

    if args.images_limit < 1:
        parser.error("--images-limit должен быть не меньше 1")

    if args.seed_limit < 1:
        parser.error("--seed-limit должен быть не меньше 1")

    if args.translate_chars < 100:
        parser.error("--translate-chars должен быть не меньше 100")

    if args.max_links < 0:
        parser.error("--max-links не может быть отрицательным")

    if args.delay < 0:
        parser.error("--delay не может быть отрицательным")


def _open_graph(paths: OutputPaths) -> None:
    """Открывает HTML-граф в браузере; на код возврата не влияет."""

    graph_path = paths.graph_html.resolve()

    if not graph_path.exists():
        print(f"[ОШИБКА] Файл графа не найден: {graph_path}")
        return

    try:
        opened = webbrowser.open(graph_path.as_uri())
    except Exception as error:
        print(f"[ПРЕДУПРЕЖДЕНИЕ] Не удалось открыть граф: {error}")
        return

    if not opened:
        print(
            "[ПРЕДУПРЕЖДЕНИЕ] Не удалось открыть браузер. "
            f"Откройте файл вручную: {graph_path}"
        )


def run(args) -> int:
    paths = OutputPaths.from_output(args.output)
    contact = resolve_contact()

    warnings: list[str] = []
    timings: dict[str, float] = {}
    sources: dict[str, dict] = {}
    started = time.monotonic()

    def mark(name: str, status: str, count: int = 0) -> None:
        sources[name] = {"status": status, "count": count}

    print("=" * 50)
    print("WIKIMEDIA DATA COLLECTOR")
    print("=" * 50)
    print(f"Запрос: {args.query}")
    print(f"Язык: {args.language}")
    print(f"Лимит статей: {args.limit}")
    print(f"Каталог результатов: {paths.root}")

    if contact.warning:
        print(f"[ПРЕДУПРЕЖДЕНИЕ] {contact.warning}")
        warnings.append(contact.warning)

    legacy_files = [
        name
        for name in ("articles.json", "images.json")
        if (paths.root / name).exists()
    ]

    if legacy_files:
        legacy_message = (
            "В каталоге результатов остались файлы предыдущей версии ("
            + ", ".join(legacy_files)
            + "). Они больше не обновляются — удалите их, "
            "чтобы в репозитории не было устаревших данных."
        )
        print(f"[ПРЕДУПРЕЖДЕНИЕ] {legacy_message}")
        warnings.append(legacy_message)

    # --- 1. Википедия --------------------------------------------------------

    stage_started = time.monotonic()

    try:
        wikipedia = WikipediaCollector(
            language=args.language,
            delay=args.delay,
            contact=contact.value,
            max_links=args.max_links,
            relevance=args.relevance,
        )
        articles = wikipedia.collect_articles(
            query=args.query,
            max_articles=args.limit,
            seed_limit=args.seed_limit,
        )
    except WikimediaError as error:
        print(f"\n[ОШИБКА WIKIPEDIA] {error}")
        return EXIT_FATAL
    finally:
        timings["wikipedia"] = round(time.monotonic() - stage_started, 1)

    if not articles:
        print("\n[РЕЗУЛЬТАТ] Не удалось собрать статьи.")
        return EXIT_FATAL

    unique_articles = {normalize_title(article.title) for article in articles}
    mark("wikipedia", "ok", len(unique_articles))

    # --- 2. Изображения Commons ---------------------------------------------

    stage_started = time.monotonic()
    images: list[dict] = []

    try:
        commons = CommonsCollector(delay=args.delay, contact=contact.value)
        images = commons.collect_for_articles(
            articles, images_per_article=args.images_limit
        )
        mark("commons", "ok" if images else "empty", len(images))

        if not images:
            warnings.append("Commons: изображения не найдены.")
    except CommonsError as error:
        print(f"\n[ОШИБКА COMMONS] {error}")
        warnings.append(f"Commons: {error}")
        mark("commons", "failed")
    finally:
        timings["commons"] = round(time.monotonic() - stage_started, 1)

    # --- 3. Викиданные -------------------------------------------------------

    stage_started = time.monotonic()
    wikidata_entities: dict[str, dict] = {}

    if args.no_wikidata:
        mark("wikidata", "disabled")
    else:
        qids = [article.qid for article in articles if article.qid]

        if not qids:
            mark("wikidata", "empty")
            warnings.append(
                "Викиданные: у статей нет Q-идентификаторов."
            )
        else:
            try:
                wikidata = WikidataCollector(
                    delay=args.delay, contact=contact.value
                )
                wikidata_entities = wikidata.collect_for_articles(articles)
                mark(
                    "wikidata",
                    "ok" if wikidata_entities else "empty",
                    len(wikidata_entities),
                )
            except WikimediaError as error:
                print(f"\n[ОШИБКА ВИКИДАННЫХ] {error}")
                warnings.append(f"Викиданные: {error}")
                mark("wikidata", "failed")

    timings["wikidata"] = round(time.monotonic() - stage_started, 1)

    # --- 4. Викисловарь ------------------------------------------------------

    stage_started = time.monotonic()
    wiktionary_entries: list[dict] = []

    if args.no_wiktionary:
        mark("wiktionary", "disabled")
    else:
        try:
            wiktionary = WiktionaryCollector(
                delay=args.delay, contact=contact.value
            )
            wiktionary_entries = wiktionary.collect_for_articles(
                articles, extra_terms=[args.query]
            )
            found = sum(
                1 for entry in wiktionary_entries if entry.get("found")
            )
            mark(
                "wiktionary",
                "ok" if found else "empty",
                found,
            )
        except WikimediaError as error:
            print(f"\n[ОШИБКА ВИКИСЛОВАРЯ] {error}")
            warnings.append(f"Викисловарь: {error}")
            mark("wiktionary", "failed")

    timings["wiktionary"] = round(time.monotonic() - stage_started, 1)

    # --- 5. Автоперевод ------------------------------------------------------

    stage_started = time.monotonic()
    translation_stats = {"translated": 0, "failed": 0}

    if args.no_translate:
        mark("translation", "disabled")
    else:
        languages = parse_translate_languages(args.translate_languages)

        def wikipedia_factory(language: str) -> WikipediaCollector:
            return WikipediaCollector(
                language=language,
                delay=args.delay,
                contact=contact.value,
                max_links=0,
            )

        translator = Translator(
            target="ru",
            cache_path=paths.cache_dir / "translations.json",
        )
        service = TranslationService(
            wikipedia_factory=wikipedia_factory,
            translator=translator,
            languages=languages,
            max_chars=args.translate_chars,
        )

        try:
            translation_stats = service.translate_articles(articles)
        except Exception as error:  # перевод не должен ронять сбор
            warnings.append(f"Перевод: {error}")
            print(f"\n[ПРЕДУПРЕЖДЕНИЕ] Перевод прерван: {error}")

        if service.warnings:
            warnings.extend(service.warnings[:10])
            print(
                f"[ПРЕДУПРЕЖДЕНИЕ] Проблем перевода: "
                f"{len(service.warnings)}"
            )

        mark(
            "translation",
            (
                "ok"
                if translation_stats["translated"]
                else "failed"
                if translation_stats["failed"]
                else "empty"
            ),
            translation_stats["translated"],
        )

    timings["translation"] = round(time.monotonic() - stage_started, 1)

    # --- 6. Граф -------------------------------------------------------------

    stage_started = time.monotonic()

    try:
        graph_stats, graph_data = build_graph(articles, base_dir=paths.root)
        mark("graph", "ok", graph_stats.nodes)
    except GraphError as error:
        print(f"\n[ОШИБКА ГРАФА] {error}")
        return EXIT_FATAL

    timings["graph"] = round(time.monotonic() - stage_started, 1)

    # --- 7. Единый JSON ------------------------------------------------------

    timings["total"] = round(time.monotonic() - started, 1)

    dataset = build_dataset(
        query=args.query,
        language=args.language,
        requested_limit=args.limit,
        articles=articles,
        images=images,
        graphs=graph_data,
        wikidata=wikidata_entities,
        wiktionary=wiktionary_entries,
        warnings=warnings,
        timings=timings,
        sources=sources,
    )

    try:
        save_dataset(dataset, paths.dataset)
    except StorageError as error:
        print(f"\n[ОШИБКА СОХРАНЕНИЯ] {error}")
        return EXIT_FATAL

    # --- 8. Итоговый отчёт ---------------------------------------------------

    found_definitions = sum(
        1 for entry in wiktionary_entries if entry.get("found")
    )

    print("\n" + "=" * 50)
    print("ИТОГОВЫЙ ОТЧЁТ")
    print("=" * 50)
    print(
        f"Статей собрано: {len(articles)} "
        f"(уникальных: {len(unique_articles)}) из {args.limit}"
    )
    print(
        f"Граф: {graph_stats.nodes} узлов, "
        f"{graph_stats.edges} связей"
    )
    print(f"Изображений: {len(images)}")
    print(f"Сущностей Викиданных: {len(wikidata_entities)}")
    print(
        f"Словарных статей: {len(wiktionary_entries)} "
        f"(с определениями: {found_definitions})"
    )
    print(
        f"Переведено фрагментов: {translation_stats['translated']} "
        f"(не удалось: {translation_stats['failed']})"
    )
    print(f"JSON: {paths.dataset.resolve()}")
    print(f"Граф HTML: {paths.graph_html.resolve()}")
    print(f"Граф DOT: {paths.graph_dot.resolve()}")

    stage_timings = ", ".join(
        f"{name} {value:.1f} с"
        for name, value in timings.items()
        if name != "total"
    )
    print(f"Время: {timings['total']:.1f} с ({stage_timings})")

    if warnings:
        print(
            f"Предупреждений: {len(warnings)} "
            f"(подробности в metadata.warnings)"
        )

    # --- 9. Показ графа ------------------------------------------------------

    if args.show:
        _open_graph(paths)

    shortfall = (
        len(unique_articles) < args.limit
        or graph_stats.nodes < args.limit
    )
    failed_sources = [
        name
        for name, info in sources.items()
        if info.get("status") == "failed"
    ]

    if shortfall or failed_sources:
        reasons: list[str] = []

        if len(unique_articles) < args.limit:
            reasons.append(
                f"статей {len(unique_articles)} вместо {args.limit}"
            )

        if graph_stats.nodes < args.limit:
            reasons.append(
                f"узлов в графе {graph_stats.nodes} вместо {args.limit}"
            )

        if failed_sources:
            reasons.append("сбои: " + ", ".join(failed_sources))

        print("[ЧАСТИЧНО] " + "; ".join(reasons) + ".")

        if args.strict:
            return EXIT_FATAL

        return EXIT_PARTIAL

    print(
        f"[УСПЕХ] Собрано {len(unique_articles)} уникальных статей, "
        f"в графе {graph_stats.nodes} узлов."
    )

    if graph_stats.nodes < graph_stats.required:
        print(
            f"[ПРЕДУПРЕЖДЕНИЕ] Для задания нужно минимум "
            f"{graph_stats.required} узлов."
        )

    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    # Чтобы прогресс был виден сразу, даже когда вывод идёт через tee/redirect.
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError, OSError):
        pass

    parser = build_parser()
    args = parser.parse_args(argv)
    _validate_args(parser, args)

    try:
        return run(args)
    except KeyboardInterrupt:
        print("\n[ОТМЕНА] Сбор прерван пользователем.")
        return 130
    except requests.exceptions.RequestException:
        print("\n[ОШИБКА] Не удалось выполнить сетевой запрос.")
        return EXIT_FATAL
    except WikimediaError as error:
        print(f"\n[ОШИБКА WIKIMEDIA] {error}")
        return EXIT_FATAL
    except Exception as error:
        print(f"\n[НЕПРЕДВИДЕННАЯ ОШИБКА] {error}")
        return EXIT_FATAL


if __name__ == "__main__":
    sys.exit(main())
