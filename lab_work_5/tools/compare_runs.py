"""Сравнивает два прогона main.py на воспроизводимость.

Использование:
    python tools/compare_runs.py output/repro_a output/repro_b
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path


def load_json(path: Path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def compare_topics(path_a: Path, path_b: Path) -> list[str]:
    problems = []

    topics_a = load_json(path_a)
    topics_b = load_json(path_b)

    if topics_a["n_topics"] != topics_b["n_topics"]:
        problems.append(
            f"{path_a.name}: K {topics_a['n_topics']} != {topics_b['n_topics']}"
        )

    coherence_delta = abs(
        topics_a["coherence_c_v"] - topics_b["coherence_c_v"]
    )

    if coherence_delta > 1e-9:
        problems.append(
            f"{path_a.name}: coherence diff {coherence_delta:.3e}"
        )

    words_a = [
        word["word"]
        for topic in topics_a["topics"]
        for word in topic["words"]
    ]
    words_b = [
        word["word"]
        for topic in topics_b["topics"]
        for word in topic["words"]
    ]

    if words_a != words_b:
        problems.append(f"{path_a.name}: top words differ")

    return problems


def compare_doc_topics(path_a: Path, path_b: Path) -> list[str]:
    with path_a.open(encoding="utf-8") as file:
        rows_a = list(csv.DictReader(file))
    with path_b.open(encoding="utf-8") as file:
        rows_b = list(csv.DictReader(file))

    if len(rows_a) != len(rows_b):
        return [f"{path_a.name}: document count differs"]

    differences = sum(
        1
        for row_a, row_b in zip(rows_a, rows_b)
        if row_a["dominant_topic"] != row_b["dominant_topic"]
    )

    return (
        [f"{path_a.name}: {differences} different dominant topics"]
        if differences
        else []
    )


def main() -> int:
    if len(sys.argv) != 3:
        print("Использование: compare_runs.py PREFIX_A PREFIX_B", file=sys.stderr)
        return 2

    prefix_a = Path(sys.argv[1])
    prefix_b = Path(sys.argv[2])

    run_a = load_json(Path(f"{prefix_a}_run.json"))
    run_b = load_json(Path(f"{prefix_b}_run.json"))

    problems = []

    results_a = {item["method"]: item for item in run_a["results"]}
    results_b = {item["method"]: item for item in run_b["results"]}

    if set(results_a) != set(results_b):
        problems.append("набор методов отличается")

    for method in sorted(set(results_a) & set(results_b)):
        if results_a[method]["n_topics"] != results_b[method]["n_topics"]:
            problems.append(
                f"{method}: K {results_a[method]['n_topics']} != "
                f"{results_b[method]['n_topics']}"
            )

        delta = abs(
            results_a[method]["coherence_c_v"]
            - results_b[method]["coherence_c_v"]
        )

        if delta > 1e-9:
            problems.append(f"{method}: coherence diff {delta:.3e}")

        topics_file = f"_{method}_topics.json"
        problems.extend(
            compare_topics(
                Path(f"{prefix_a}{topics_file}"),
                Path(f"{prefix_b}{topics_file}"),
            )
        )

        doc_topics_file = f"_{method}_doc_topics.csv"
        problems.extend(
            compare_doc_topics(
                Path(f"{prefix_a}{doc_topics_file}"),
                Path(f"{prefix_b}{doc_topics_file}"),
            )
        )

    if problems:
        print("РАСХОЖДЕНИЯ:")
        for problem in problems:
            print(f"  - {problem}")
        return 1

    print("OK: прогоны полностью совпадают (K, coherence, топ-слова, топики документов)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
