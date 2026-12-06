from pathlib import Path

import pytest

import run_spider
from run_spider import (
    build_feeds,
    build_parser,
    export_problems,
    parse_args,
    prepare_feeds,
    resolve_exit_code,
)


def test_parser_defaults():
    args = parse_args(["--spider", "news"])

    assert args.spider == "news"
    assert args.keywords == ""
    assert args.limit == 100
    assert args.days is None
    assert args.category == ""
    assert args.stores == ""
    assert args.output is None


def test_parser_supports_all_documented_options():
    args = parse_args(
        [
            "--spider",
            "ecommerce",
            "--keywords",
            "zelda,mario",
            "--limit",
            "120",
            "--category",
            "nintendo",
            "--stores",
            "oxylabs",
            "--output",
            "data/exports/custom.csv",
        ]
    )

    assert args.keywords == "zelda,mario"
    assert args.limit == 120
    assert args.category == "nintendo"
    assert args.stores == "oxylabs"
    assert args.output == "data/exports/custom.csv"


def test_parser_rejects_non_positive_limit():
    with pytest.raises(SystemExit):
        parse_args(["--spider", "news", "--limit", "0"])


def test_parser_rejects_unknown_output_extension():
    with pytest.raises(SystemExit):
        parse_args(["--spider", "news", "--output", "news.txt"])


def test_build_feeds_writes_json_and_csv_by_default():
    feeds = build_feeds(None, "news")

    paths = {Path(path).name for path in feeds}

    assert paths == {"news_final.json", "news_final.csv"}
    assert {options["format"] for options in feeds.values()} == {"json", "csv"}
    assert all(options["mode"] == "overwrite" for options in feeds.values())
    assert all(options["store_empty"] is False for options in feeds.values())


def test_build_feeds_honours_single_output():
    feeds = build_feeds("out/products.csv", "ecommerce")

    assert len(feeds) == 1
    assert Path(next(iter(feeds))) == Path("out/products.csv")
    assert next(iter(feeds.values()))["format"] == "csv"


def test_prepare_feeds_creates_directory_and_removes_stale_file(tmp_path):
    output = tmp_path / "nested" / "news.json"
    output.parent.mkdir(parents=True)
    output.write_text("stale", encoding="utf-8")

    prepare_feeds({str(output): {"format": "json"}})

    assert not output.exists()


def test_export_problems_detects_missing_and_empty_files(tmp_path):
    missing = tmp_path / "missing.json"
    empty = tmp_path / "empty.csv"
    empty.touch()
    good = tmp_path / "good.json"
    good.write_text("[]", encoding="utf-8")

    problems = export_problems(
        {
            str(missing): {},
            str(empty): {},
            str(good): {},
        }
    )

    assert len(problems) == 2
    assert any("не создан" in problem for problem in problems)
    assert any("пустой" in problem for problem in problems)


def test_resolve_exit_code():
    assert resolve_exit_code(items=0, problems=[]) == 1
    assert resolve_exit_code(items=5, problems=[]) == 0
    assert resolve_exit_code(items=0, problems=["no file"]) == 1
    assert resolve_exit_code(items=10, problems=["no file"]) == 1


def test_parser_help_lists_spiders(capsys):
    parser = build_parser()

    with pytest.raises(SystemExit):
        parser.parse_args(["--help"])

    captured = capsys.readouterr()
    assert "news" in captured.out
    assert "ecommerce" in captured.out


class _DummySignals:
    def __init__(self):
        self.handlers = []

    def connect(self, handler, signal=None):
        self.handlers.append(handler)


class _DummyCrawler:
    def __init__(self):
        self.signals = _DummySignals()


class _DummyProcess:
    """Подменяет CrawlerProcess: сеть и реактор в тестах не нужны."""

    def __init__(self, settings):
        self.settings = settings
        self.crawler = None
        self.crawl_kwargs = {}

    def create_crawler(self, spider_class):
        self.crawler = _DummyCrawler()
        return self.crawler

    def crawl(self, crawler, **kwargs):
        self.crawl_kwargs = kwargs

    def start(self):
        pass


def test_main_returns_nonzero_when_nothing_scraped(monkeypatch, tmp_path):
    monkeypatch.setattr(run_spider, "CrawlerProcess", _DummyProcess)

    output = tmp_path / "live" / "news.json"
    exit_code = run_spider.main(
        ["--spider", "news", "--limit", "1", "--output", str(output)]
    )

    assert exit_code == 1
    assert not output.exists()


def test_main_returns_zero_when_items_are_exported(monkeypatch, tmp_path):
    output = tmp_path / "live" / "news.json"
    output.parent.mkdir(parents=True)

    class _ExportingProcess(_DummyProcess):
        def start(self):
            output.write_text("[]", encoding="utf-8")
            self.crawler.signals.handlers[0]({}, None, None)

    monkeypatch.setattr(run_spider, "CrawlerProcess", _ExportingProcess)

    exit_code = run_spider.main(
        ["--spider", "news", "--limit", "1", "--output", str(output)]
    )

    assert exit_code == 0
    assert output.exists()
