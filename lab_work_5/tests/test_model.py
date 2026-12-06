import numpy as np
import pytest

from model import (
    extract_topics,
    find_best_k,
    normalize_doc_topic,
    train_model,
    vectorize,
)

DOCS = [
    "чай черный листовой аромат",
    "чай зеленый жасмин",
    "кофе зерно арабика",
    "кофе молотый обжарка",
    "ноутбук процессор память",
    "ноутбук экран клавиатура",
]


def build_matrix(method):
    return vectorize(
        DOCS,
        method,
        min_df=1,
        max_df=1.0,
        ngram_range=(1, 1),
        max_features=100,
    )


@pytest.mark.parametrize("method", ["nmf", "lda"])
def test_train_model_is_deterministic(method):
    matrix, _, features = build_matrix(method)
    tokenized = [document.split() for document in DOCS]

    model_a, coherence_a = train_model(
        matrix,
        features,
        tokenized,
        method,
        2,
        seed=42,
        max_iter=200 if method == "nmf" else 20,
    )
    model_b, coherence_b = train_model(
        matrix,
        features,
        tokenized,
        method,
        2,
        seed=42,
        max_iter=200 if method == "nmf" else 20,
    )

    assert np.allclose(model_a.components_, model_b.components_)
    assert coherence_a == pytest.approx(coherence_b, abs=1e-9)
    assert np.isfinite(coherence_a)


def test_normalize_doc_topic_sums_to_one():
    matrix, _, features = build_matrix("nmf")
    tokenized = [document.split() for document in DOCS]
    model, _ = train_model(matrix, features, tokenized, "nmf", 2, seed=42)

    normalized = normalize_doc_topic(model.transform(matrix))

    assert np.allclose(normalized.sum(axis=1), 1.0)


def test_extract_topics_has_expected_shape():
    matrix, _, features = build_matrix("nmf")
    tokenized = [document.split() for document in DOCS]
    model, _ = train_model(matrix, features, tokenized, "nmf", 2, seed=42)

    topics = extract_topics(model, features, n_top_words=4)

    assert len(topics) == 2
    assert len(topics[0]["words"]) == 4
    assert topics[0]["label"]
    assert topics[0]["words"][0]["weight"] >= topics[0]["words"][-1]["weight"]


def test_find_best_k_returns_best_in_range():
    matrix, _, features = build_matrix("nmf")
    tokenized = [document.split() for document in DOCS]

    best_k, k_values, scores, details = find_best_k(
        matrix,
        features,
        tokenized,
        "nmf",
        min_k=2,
        max_k=3,
        seed=42,
        show_progress=False,
    )

    assert best_k in (2, 3)
    assert k_values == [2, 3]
    assert len(scores) == 2
    assert len(details) == 2
    assert best_k == k_values[int(np.argmax(scores))]
