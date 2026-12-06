"""CLI тематического моделирования (ЛР5).

Примеры:
    python main.py --dataset news --method both --topics 10 --compare --output news_both
    python main.py --dataset mixed --method lda --topics auto --min-k 3 --max-k 20
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

# Воспроизводимость BLAS: до импорта numpy
for _variable in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_variable, "1")

from model import (  # noqa: E402
    DEFAULT_SEED,
    extract_topics,
    find_best_k,
    normalize_doc_topic,
    train_model,
    vectorize,
)
from preprocess import (  # noqa: E402
    DATASET_CHOICES,
    DATA_DIR,
    dataset_stats,
    load_dataset,
)
from visualize import (  # noqa: E402
    plot_coherence,
    plot_doc_topic_heatmap,
    plot_top_words,
    plot_topic_distribution,
)

PROJECT_ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_ROOT / "output"
DEFAULT_MIN_K = 3
DEFAULT_MAX_K = 20

PACKAGES = [
    "numpy",
    "pandas",
    "scikit-learn",
    "scipy",
    "gensim",
    "pymorphy3",
    "beautifulsoup4",
    "matplotlib",
    "seaborn",
    "tqdm",
]


def positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"ожидалось целое число, получено {value!r}"
        ) from exc

    if parsed <= 0:
        raise argparse.ArgumentTypeError("значение должно быть больше нуля")

    return parsed


def topics_type(value: str):
    if value == "auto":
        return "auto"

    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "--topics: укажите целое число или 'auto'"
        ) from exc

    if parsed < 2:
        raise argparse.ArgumentTypeError("--topics: K должно быть >= 2")

    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="ЛР5: тематическое моделирование веб-данных (LDA/NMF)"
    )
    parser.add_argument(
        "--dataset",
        choices=DATASET_CHOICES,
        required=True,
        help="news | products | reviews | mixed",
    )
    parser.add_argument(
        "--method",
        choices=["lda", "nmf", "both"],
        default="lda",
        help="Метод тематического моделирования",
    )
    parser.add_argument(
        "--topics",
        type=topics_type,
        default=10,
        help="Число топиков или 'auto' (перебор K по coherence)",
    )
    parser.add_argument(
        "--min-k",
        type=positive_int,
        default=DEFAULT_MIN_K,
        help=f"Минимальное K для auto (по умолчанию {DEFAULT_MIN_K})",
    )
    parser.add_argument(
        "--max-k",
        type=positive_int,
        default=DEFAULT_MAX_K,
        help=f"Максимальное K для auto (по умолчанию {DEFAULT_MAX_K})",
    )
    parser.add_argument(
        "--compare",
        action="store_true",
        help="Сравнить LDA и NMF и сохранить comparison.json/csv",
    )
    parser.add_argument(
        "--limit",
        type=positive_int,
        default=None,
        help="Ограничить число документов (для mixed — на каждый источник)",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Префикс выходных файлов (по умолчанию <dataset>_<method>)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"Random seed (по умолчанию {DEFAULT_SEED})",
    )
    parser.add_argument(
        "--top-words",
        type=positive_int,
        default=10,
        help="Сколько топ-слов сохранять для каждого топика",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Не показывать progress bar при --topics auto",
    )

    return parser


def resolve_output_prefix(
    value: str | None,
    dataset: str,
    method: str,
) -> Path:
    raw = value or f"{dataset}_{method}"
    path = Path(raw)

    if path.is_absolute():
        return path

    if path.parts and path.parts[0] == "output":
        return PROJECT_ROOT / path

    return OUTPUT_DIR / path


def package_versions() -> dict[str, str]:
    versions = {}

    for package in PACKAGES:
        try:
            versions[package] = version(package)
        except PackageNotFoundError:
            versions[package] = "NOT INSTALLED"

    return versions


def file_sha256(path: Path) -> str | None:
    if not path.exists():
        return None

    digest = hashlib.sha256()

    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)

    print(f"  Сохранено: {path}")


def write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames,
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(rows)

    print(f"  Сохранено: {path}")


def save_corpus(dataframe, path: Path) -> None:
    rows = [
        {
            "doc_id": row.doc_id,
            "source": row.source,
            "title": row.title,
            "clean_text": row.clean_text,
            "token_count": len(row.tokens),
        }
        for row in dataframe.itertuples(index=False)
    ]

    write_csv(
        path,
        rows,
        ["doc_id", "source", "title", "clean_text", "token_count"],
    )


def save_topics(
    topics: list[dict],
    method: str,
    n_topics: int,
    coherence: float,
    json_path: Path,
    csv_path: Path,
) -> None:
    write_json(
        json_path,
        {
            "method": method,
            "n_topics": n_topics,
            "coherence_c_v": round(coherence, 6),
            "topics": topics,
        },
    )

    rows = [
        {
            "topic_id": topic["topic_id"],
            "topic_label": topic["label"],
            "rank": word["rank"],
            "word": word["word"],
            "weight": word["weight"],
        }
        for topic in topics
        for word in topic["words"]
    ]

    write_csv(
        csv_path,
        rows,
        ["topic_id", "topic_label", "rank", "word", "weight"],
    )


def save_doc_topics(
    dataframe,
    doc_topic,
    n_topics: int,
    csv_path: Path,
    json_path: Path,
) -> list[int]:
    normalized = normalize_doc_topic(doc_topic)
    dominant_topics: list[int] = []
    rows = []

    for index, row in enumerate(dataframe.itertuples(index=False)):
        probabilities = normalized[index]
        dominant = int(probabilities.argmax())
        dominant_topics.append(dominant + 1)

        record = {
            "doc_id": row.doc_id,
            "source": row.source,
            "title": row.title,
            "dominant_topic": dominant + 1,
            "dominant_probability": round(float(probabilities[dominant]), 6),
        }

        for topic_index in range(n_topics):
            record[f"topic_{topic_index + 1}"] = round(
                float(probabilities[topic_index]), 6
            )

        rows.append(record)

    fields = [
        "doc_id",
        "source",
        "title",
        "dominant_topic",
        "dominant_probability",
        *[f"topic_{index + 1}" for index in range(n_topics)],
    ]

    write_csv(csv_path, rows, fields)
    write_json(json_path, {"n_topics": n_topics, "documents": rows})

    return dominant_topics


def write_comparison(
    results: list[dict],
    json_path: Path,
    csv_path: Path,
) -> None:
    write_json(json_path, {"methods": results})
    write_csv(
        csv_path,
        results,
        ["method", "n_topics", "coherence_c_v", "seconds"],
    )


def write_run_metadata(
    path: Path,
    args,
    dataframe,
    results: list[dict],
    elapsed: float,
    outputs: list[str],
) -> None:
    used_files = (
        ["news.csv", "products.csv", "reviews.csv"]
        if args.dataset == "mixed"
        else [f"{args.dataset}.csv"]
    )

    payload = {
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "command": " ".join([Path(sys.executable).name, *sys.argv]),
        "dataset": args.dataset,
        "method": args.method,
        "requested_topics": args.topics,
        "min_k": args.min_k,
        "max_k": args.max_k,
        "limit": args.limit,
        "seed": args.seed,
        "top_words": args.top_words,
        "documents": len(dataframe),
        "documents_by_source": dataset_stats(dataframe),
        "data_files": {
            filename: file_sha256(DATA_DIR / filename)
            for filename in used_files
        },
        "package_versions": package_versions(),
        "results": results,
        "elapsed_seconds": round(elapsed, 2),
        "outputs": outputs,
    }

    write_json(path, payload)


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.min_k < 2:
        parser.error("--min-k должно быть >= 2")

    if args.max_k <= args.min_k:
        parser.error("--max-k должно быть больше --min-k")

    if args.topics != "auto" and args.topics < 2:
        parser.error("--topics должно быть >= 2")

    started = time.perf_counter()

    print(f"Загрузка датасета: {args.dataset}")
    try:
        dataframe = load_dataset(
            args.dataset,
            limit=args.limit,
            seed=args.seed,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Ошибка загрузки данных: {exc}", file=sys.stderr)
        return 1

    if len(dataframe) < 2:
        print(
            "Недостаточно документов после предобработки: "
            f"{len(dataframe)}. Проверьте данные и --limit.",
            file=sys.stderr,
        )
        return 1

    stats = dataset_stats(dataframe)
    print(f"Документов: {len(dataframe)} {stats}")

    prefix = resolve_output_prefix(args.output, args.dataset, args.method)
    prefix.parent.mkdir(parents=True, exist_ok=True)

    outputs: list[str] = []
    corpus_path = Path(f"{prefix}_corpus.csv")
    save_corpus(dataframe, corpus_path)
    outputs.append(str(corpus_path))

    methods = (
        ["lda", "nmf"]
        if args.compare or args.method == "both"
        else [args.method]
    )

    results: list[dict] = []
    texts = dataframe["clean_text"].tolist()
    tokenized = dataframe["tokens"].tolist()

    for method in methods:
        print(f"\n=== {method.upper()} ===")
        method_started = time.perf_counter()

        try:
            matrix, _, feature_names = vectorize(texts, method)
        except ValueError as exc:
            print(
                f"Ошибка векторизации ({method}): {exc}. "
                f"Попробуйте --limit больше или другие данные.",
                file=sys.stderr,
            )
            return 1

        if matrix.shape[1] == 0:
            print(
                f"Пустой словарь после фильтрации ({method}). "
                "Уменьшите min_df/max_df в model.py.",
                file=sys.stderr,
            )
            return 1

        if args.topics == "auto":
            best_k, k_values, scores, k_details = find_best_k(
                matrix,
                feature_names,
                tokenized,
                method,
                min_k=args.min_k,
                max_k=args.max_k,
                seed=args.seed,
                show_progress=not args.quiet,
            )
            coherence_path = Path(f"{prefix}_{method}_coherence.png")
            plot_coherence(
                k_values,
                scores,
                best_k,
                f"Выбор K ({method.upper()}, c_v)",
                str(coherence_path),
            )
            outputs.append(str(coherence_path))
            n_topics = best_k

            print(
                f"Оптимальное K={best_k} "
                f"(coherence={scores[k_values.index(best_k)]:.4f})"
            )
        else:
            n_topics = args.topics
            k_details = []

        try:
            model, coherence = train_model(
                matrix,
                feature_names,
                tokenized,
                method,
                n_topics,
                seed=args.seed,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"Ошибка обучения ({method}): {exc}", file=sys.stderr)
            return 1

        method_elapsed = time.perf_counter() - method_started
        print(f"Coherence Score (c_v): {coherence:.4f}")
        print(f"Время метода: {method_elapsed:.1f} c")

        topics = extract_topics(model, feature_names, args.top_words)
        topics_json = Path(f"{prefix}_{method}_topics.json")
        topics_csv = Path(f"{prefix}_{method}_topics.csv")
        save_topics(
            topics,
            method,
            n_topics,
            coherence,
            topics_json,
            topics_csv,
        )
        outputs.extend([str(topics_json), str(topics_csv)])

        doc_topic = model.transform(matrix)
        doc_topic_csv = Path(f"{prefix}_{method}_doc_topics.csv")
        doc_topic_json = Path(f"{prefix}_{method}_doc_topics.json")
        dominant_topics = save_doc_topics(
            dataframe,
            doc_topic,
            n_topics,
            doc_topic_csv,
            doc_topic_json,
        )
        outputs.extend([str(doc_topic_csv), str(doc_topic_json)])

        words_path = Path(f"{prefix}_{method}_words.png")
        plot_top_words(
            model,
            feature_names,
            args.top_words,
            f"{method.upper()} (K={n_topics})",
            str(words_path),
        )
        outputs.append(str(words_path))

        labels = [
            f"{row.doc_id}: {row.title[:40]}"
            for row in dataframe.itertuples(index=False)
        ]
        heatmap_path = Path(f"{prefix}_{method}_heatmap.png")
        plot_doc_topic_heatmap(
            normalize_doc_topic(doc_topic),
            labels,
            f"{method.upper()} (K={n_topics})",
            str(heatmap_path),
        )
        outputs.append(str(heatmap_path))

        distribution_path = Path(f"{prefix}_{method}_distribution.png")
        plot_topic_distribution(
            dominant_topics,
            n_topics,
            f"Распределение документов по топикам ({method.upper()})",
            str(distribution_path),
        )
        outputs.append(str(distribution_path))

        results.append(
            {
                "method": method,
                "n_topics": n_topics,
                "coherence_c_v": round(coherence, 6),
                "seconds": round(method_elapsed, 2),
                "k_search": k_details,
            }
        )

    if len(results) > 1:
        print("\n=== СРАВНЕНИЕ ===")
        comparison_json = Path(f"{prefix}_comparison.json")
        comparison_csv = Path(f"{prefix}_comparison.csv")
        write_comparison(results, comparison_json, comparison_csv)
        outputs.extend([str(comparison_json), str(comparison_csv)])

        for result in results:
            print(
                f"{result['method'].upper()}: K={result['n_topics']}, "
                f"coherence={result['coherence_c_v']:.4f}"
            )

    elapsed = time.perf_counter() - started
    run_path = Path(f"{prefix}_run.json")
    write_run_metadata(run_path, args, dataframe, results, elapsed, outputs)
    outputs.append(str(run_path))

    print(f"\nГотово за {elapsed:.1f} c. Файлов: {len(outputs)}")
    print(f"Префикс: {prefix}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
