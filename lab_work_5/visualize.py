"""Визуализация тем и матрицы «документ — топик»."""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import seaborn as sns

plt.rcParams["font.family"] = "DejaVu Sans"


def _save(path: str) -> None:
    plt.savefig(path, bbox_inches="tight", dpi=120)
    plt.close()
    print(f"  Сохранено: {path}")


def plot_top_words(
    model,
    feature_names,
    n_top_words: int,
    title: str,
    output_path: str,
) -> None:
    n_topics = model.n_components
    n_cols = 5
    n_rows = (n_topics + n_cols - 1) // n_cols

    fig, axes = plt.subplots(
        n_rows,
        n_cols,
        figsize=(4.6 * n_cols, 3.4 * n_rows),
        squeeze=False,
    )
    axes = axes.flatten()

    for topic_index, topic in enumerate(model.components_):
        top_indices = topic.argsort()[: -n_top_words - 1 : -1]
        top_words = [str(feature_names[index]) for index in top_indices]
        weights = topic[top_indices]

        axis = axes[topic_index]
        axis.barh(top_words, weights, height=0.7, color="teal")
        axis.set_title(f"Топик {topic_index + 1}", fontsize=12)
        axis.invert_yaxis()
        axis.tick_params(axis="y", labelsize=9)

    for index in range(n_topics, len(axes)):
        axes[index].axis("off")

    fig.suptitle(title, fontsize=16)
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    _save(output_path)


def plot_coherence(
    k_values: list[int],
    scores: list[float],
    best_k: int,
    title: str,
    output_path: str,
) -> None:
    plt.figure(figsize=(10, 6))
    plt.plot(k_values, scores, marker="o", linewidth=2, color="teal")
    plt.axvline(
        best_k,
        color="red",
        linestyle="--",
        label=f"Оптимум K={best_k}",
    )

    if best_k in k_values:
        best_score = scores[k_values.index(best_k)]
        plt.scatter([best_k], [best_score], color="red", zorder=5)
        plt.annotate(
            f"{best_score:.4f}",
            (best_k, best_score),
            textcoords="offset points",
            xytext=(8, 8),
        )

    plt.title(title, fontsize=14)
    plt.xlabel("Число топиков K")
    plt.ylabel("Coherence Score (c_v)")
    plt.xticks(k_values)
    plt.legend()
    plt.grid(True, alpha=0.3)
    _save(output_path)


def plot_doc_topic_heatmap(
    doc_topic,
    doc_labels: list[str],
    title: str,
    output_path: str,
    max_docs: int = 50,
) -> None:
    matrix = np.asarray(doc_topic)
    sample_size = min(max_docs, len(matrix))
    labels = doc_labels[:sample_size]

    plt.figure(figsize=(max(10, matrix.shape[1] * 1.1), 0.25 * sample_size + 2))
    sns.heatmap(
        matrix[:sample_size],
        cmap="YlGnBu",
        cbar=True,
        yticklabels=labels,
        xticklabels=[f"T{index + 1}" for index in range(matrix.shape[1])],
    )
    plt.title(
        f"{title}: распределение тем "
        f"(первые {sample_size} из {len(matrix)} документов)",
        fontsize=13,
    )
    plt.xlabel("Топики")
    plt.ylabel("Документы")
    plt.tight_layout()
    _save(output_path)


def plot_topic_distribution(
    dominant_topics: list[int],
    n_topics: int,
    title: str,
    output_path: str,
) -> None:
    counts = np.bincount(
        np.asarray(dominant_topics),
        minlength=n_topics + 1,
    )[1:]

    plt.figure(figsize=(max(8, n_topics * 0.8), 5))
    plt.bar(range(1, n_topics + 1), counts, color="steelblue")
    plt.title(title, fontsize=13)
    plt.xlabel("Топик")
    plt.ylabel("Количество документов")
    plt.xticks(range(1, n_topics + 1))
    plt.grid(axis="y", alpha=0.3)
    _save(output_path)
