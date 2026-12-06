import csv
import json
from pathlib import Path

import preprocess
from main import main


def test_main_end_to_end_from_foreign_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    prefix = tmp_path / "e2e_news"

    exit_code = main(
        [
            "--dataset",
            "news",
            "--method",
            "nmf",
            "--topics",
            "3",
            "--limit",
            "30",
            "--output",
            str(prefix),
            "--quiet",
        ]
    )

    assert exit_code == 0

    for suffix in (
        "_corpus.csv",
        "_nmf_topics.json",
        "_nmf_topics.csv",
        "_nmf_doc_topics.csv",
        "_nmf_doc_topics.json",
        "_nmf_words.png",
        "_nmf_heatmap.png",
        "_nmf_distribution.png",
        "_run.json",
    ):
        assert Path(f"{prefix}{suffix}").exists(), suffix

    with Path(f"{prefix}_nmf_doc_topics.csv").open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file))

    assert len(rows) == 30
    assert "dominant_topic" in rows[0]
    assert "topic_3" in rows[0]

    with Path(f"{prefix}_run.json").open(encoding="utf-8") as file:
        metadata = json.load(file)

    assert metadata["dataset"] == "news"
    assert metadata["seed"] == 42
    assert metadata["documents"] == 30
    assert metadata["data_files"]["news.csv"]


def test_main_reports_missing_file_without_traceback(tmp_path, monkeypatch):
    # В пустом каталоге нет data/reviews.csv: main должен вернуть 1,
    # а не выбросить FileNotFoundError/traceback.
    monkeypatch.setattr(preprocess, "DATA_DIR", tmp_path)

    exit_code = main(
        [
            "--dataset",
            "reviews",
            "--method",
            "lda",
            "--topics",
            "2",
            "--limit",
            "5",
            "--output",
            str(tmp_path / "missing"),
        ]
    )

    assert exit_code == 1
