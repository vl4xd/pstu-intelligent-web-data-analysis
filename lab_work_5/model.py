"""Векторизация и обучение LDA/NMF с детерминированным seed."""

from __future__ import annotations

import os
import random
import sys
import time

# Однопоточные BLAS: результаты не зависят от числа ядер и планировщика
for _variable in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_variable, "1")

import numpy as np
from gensim.corpora.dictionary import Dictionary
from gensim.models.coherencemodel import CoherenceModel
from sklearn.decomposition import NMF, LatentDirichletAllocation
from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer
from tqdm import tqdm

DEFAULT_SEED = 42
DEFAULT_MAX_FEATURES = 3000
DEFAULT_MIN_DF = 3
DEFAULT_MAX_DF_LDA = 0.20
DEFAULT_MAX_DF_NMF = 0.25


def build_vectorizer(
    method: str,
    max_features: int = DEFAULT_MAX_FEATURES,
    min_df: int = DEFAULT_MIN_DF,
    max_df: float | None = None,
    ngram_range: tuple[int, int] = (1, 1),
):
    if max_df is None:
        max_df = (
            DEFAULT_MAX_DF_LDA if method == "lda" else DEFAULT_MAX_DF_NMF
        )

    if method == "lda":
        return CountVectorizer(
            max_features=max_features,
            min_df=min_df,
            max_df=max_df,
            ngram_range=ngram_range,
            token_pattern=r"(?u)\b\w+\b",
        )

    if method == "nmf":
        return TfidfVectorizer(
            max_features=max_features,
            min_df=min_df,
            max_df=max_df,
            ngram_range=ngram_range,
            sublinear_tf=True,
            token_pattern=r"(?u)\b\w+\b",
        )

    raise ValueError(f"Неизвестный метод: {method}")


def vectorize(texts: list[str], method: str, **kwargs):
    vectorizer = build_vectorizer(method, **kwargs)
    matrix = vectorizer.fit_transform(texts)
    feature_names = np.asarray(vectorizer.get_feature_names_out())

    return matrix, vectorizer, feature_names


def calculate_coherence(
    model,
    feature_names,
    tokenized_texts: list[list[str]],
    top_n: int = 10,
    seed: int = DEFAULT_SEED,
    no_below: int = 2,
) -> float:
    """Coherence c_v через gensim; np.random фиксируется для SVD."""
    topics = []

    for topic in model.components_:
        top_indices = topic.argsort()[: -top_n - 1 : -1]
        topics.append([str(feature_names[index]) for index in top_indices])

    dictionary = Dictionary(tokenized_texts)
    dictionary.filter_extremes(no_below=no_below, no_above=0.5)

    coherence_model = CoherenceModel(
        topics=topics,
        texts=tokenized_texts,
        dictionary=dictionary,
        coherence="c_v",
        processes=1,
    )

    np.random.seed(seed)
    random.seed(seed)

    return float(coherence_model.get_coherence())


def train_model(
    matrix,
    feature_names,
    tokenized_texts: list[list[str]],
    method: str,
    n_topics: int,
    seed: int = DEFAULT_SEED,
    max_iter: int | None = None,
) -> tuple[object, float]:
    np.random.seed(seed)
    random.seed(seed)

    if method == "lda":
        model = LatentDirichletAllocation(
            n_components=n_topics,
            random_state=seed,
            max_iter=max_iter or 50,
            learning_method="batch",
            n_jobs=1,
        )
    elif method == "nmf":
        model = NMF(
            n_components=n_topics,
            random_state=seed,
            init="nndsvda",
            solver="cd",
            max_iter=max_iter or 2000,
            tol=1e-4,
        )
    else:
        raise ValueError(f"Неизвестный метод: {method}")

    model.fit(matrix)
    coherence = calculate_coherence(
        model,
        feature_names,
        tokenized_texts,
        seed=seed,
    )

    return model, coherence


def find_best_k(
    matrix,
    feature_names,
    tokenized_texts: list[list[str]],
    method: str,
    min_k: int = 3,
    max_k: int = 20,
    seed: int = DEFAULT_SEED,
    show_progress: bool = True,
) -> tuple[int, list[int], list[float], list[dict]]:
    """Перебор K; при равенстве выбирается меньший K (np.argmax — первый максимум)."""
    k_values = list(range(min_k, max_k + 1))
    scores: list[float] = []
    details: list[dict] = []

    iterator = (
        tqdm(
            k_values,
            desc=f"  {method.upper()} K-search",
            unit="K",
            file=sys.stderr,
        )
        if show_progress
        else k_values
    )

    for k in iterator:
        started = time.perf_counter()

        try:
            _, score = train_model(
                matrix,
                feature_names,
                tokenized_texts,
                method,
                k,
                seed=seed,
            )
        except Exception as exc:  # noqa: BLE001
            score = float("-inf")
            print(f"  K={k}: ошибка {exc}", file=sys.stderr)

        elapsed = time.perf_counter() - started
        scores.append(score)
        details.append({"k": k, "coherence": score, "seconds": elapsed})

        if show_progress:
            iterator.set_postfix(
                {"score": f"{score:.4f}", "sec": f"{elapsed:.1f}"}
            )
        else:
            print(f"  K={k}: coherence={score:.4f} ({elapsed:.1f} c)")

    best_index = int(np.argmax(scores))
    best_k = k_values[best_index]

    return best_k, k_values, scores, details


def extract_topics(model, feature_names, n_top_words: int = 10) -> list[dict]:
    topics = []

    for topic_index, topic in enumerate(model.components_):
        top_indices = topic.argsort()[: -n_top_words - 1 : -1]
        words = [
            {
                "rank": rank,
                "word": str(feature_names[index]),
                "weight": round(float(topic[index]), 6),
            }
            for rank, index in enumerate(top_indices, start=1)
        ]
        label = ", ".join(word["word"] for word in words[:3])

        topics.append(
            {
                "topic_id": topic_index + 1,
                "label": label,
                "words": words,
            }
        )

    return topics


def normalize_doc_topic(doc_topic) -> np.ndarray:
    row_sums = doc_topic.sum(axis=1, keepdims=True)
    row_sums[row_sums == 0] = 1.0

    return doc_topic / row_sums
