import argparse
from pathlib import Path

import pytest

from main import (
    OUTPUT_DIR,
    PROJECT_ROOT,
    build_parser,
    positive_int,
    resolve_output_prefix,
    topics_type,
)


def test_parser_accepts_mixed_and_limit():
    parser = build_parser()

    args = parser.parse_args(
        [
            "--dataset",
            "mixed",
            "--method",
            "both",
            "--topics",
            "auto",
            "--limit",
            "300",
            "--compare",
            "--output",
            "mixed_run",
        ]
    )

    assert args.dataset == "mixed"
    assert args.limit == 300
    assert args.topics == "auto"
    assert args.compare is True
    assert args.output == "mixed_run"


def test_parser_rejects_non_numeric_topics():
    parser = build_parser()

    with pytest.raises(SystemExit):
        parser.parse_args(["--dataset", "news", "--topics", "abc"])


def test_parser_rejects_topics_one():
    parser = build_parser()

    with pytest.raises(SystemExit):
        parser.parse_args(["--dataset", "news", "--topics", "1"])


def test_topics_type():
    assert topics_type("auto") == "auto"
    assert topics_type("15") == 15

    with pytest.raises(argparse.ArgumentTypeError):
        topics_type("abc")


def test_positive_int():
    assert positive_int("7") == 7

    with pytest.raises(argparse.ArgumentTypeError):
        positive_int("0")


def test_output_prefix_defaults_to_output_dir():
    assert resolve_output_prefix(None, "news", "lda") == (
        OUTPUT_DIR / "news_lda"
    )


def test_output_prefix_handles_output_directory():
    assert resolve_output_prefix("output/custom", "news", "lda") == (
        PROJECT_ROOT / "output" / "custom"
    )


def test_output_prefix_keeps_absolute_path(tmp_path):
    absolute = tmp_path / "run"

    assert resolve_output_prefix(str(absolute), "news", "lda") == absolute
