"""Загрузка и предобработка корпусов для тематического моделирования.

Все пути строятся от каталога проекта, поэтому скрипт работает из любого cwd.
"""

from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import pandas as pd
import pymorphy3
from bs4 import BeautifulSoup

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
STOPWORDS_PATH = DATA_DIR / "stopwords_ru.txt"

SOURCES = {
    "news": {
        "file": "news.csv",
        "columns": ["title", "summary"],
        "title": "title",
        "id": "url",
    },
    "products": {
        "file": "products.csv",
        "columns": ["name", "description", "longDescription"],
        "title": "name",
        "id": None,
    },
    "reviews": {
        "file": "reviews.csv",
        "columns": ["product_name", "product_category", "review_text"],
        "title": "product_name",
        "id": None,
    },
}
DATASET_CHOICES = (*SOURCES, "mixed")

# Запасной список, если файл со стоп-словами не найден
FALLBACK_STOPWORDS = {
    "а", "без", "более", "больше", "будет", "будто", "бы", "был", "была",
    "были", "было", "быть", "в", "вам", "вас", "весь", "во", "вот", "все",
    "всё", "вы", "где", "да", "даже", "для", "до", "его", "ее", "её", "ей",
    "ему", "если", "есть", "еще", "ещё", "же", "за", "зачем", "здесь", "и",
    "из", "или", "им", "их", "к", "как", "какой", "когда", "кто", "куда",
    "ли", "мне", "может", "можно", "мой", "моя", "на", "над", "надо", "наш",
    "не", "него", "нее", "неё", "нет", "ни", "них", "но", "ну", "о", "об",
    "однако", "он", "она", "они", "оно", "от", "очень", "по", "под", "после",
    "потом", "почему", "при", "про", "с", "сам", "самый", "свой", "себе",
    "сейчас", "со", "так", "также", "такой", "там", "те", "тем", "то", "того",
    "тоже", "той", "только", "том", "ты", "у", "уже", "хотя", "чего", "чей",
    "чем", "что", "чтобы", "чуть", "эта", "эти", "это", "этот", "я",
}

CUSTOM_STOPWORDS = {
    # Слова, которые преподаватель назвал шумом в темах
    "первый", "вариант", "сделать", "возможность", "который", "этот",
    "свой", "весь", "мочь", "также", "например", "стать", "нужно",
    "можно", "являться", "использовать", "различный", "новый", "большой",
    "другой", "самый", "человек", "время", "год", "работа", "проект",
    "задача", "решение", "система", "данные", "код", "получить",
    "позволять", "помочь", "дело", "образ", "случай", "вид", "часть",
    "место", "день", "жизнь", "мир", "слово", "текст", "статья",
    "информация", "процесс", "использование", "наличие",
    "хабра", "привет", "неделя", "отчет",
    "январь", "февраль", "март", "апрель", "май", "июнь",
    "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь",
    # HTML/entity-мусор
    "nbsp", "div", "span", "strong", "em", "br", "table", "tbody", "thead",
    "tr", "td", "th", "ul", "ol", "li", "font", "style", "class", "href",
    "src", "img", "width", "height", "color", "size", "background", "align",
    "border", "body", "html", "amp", "quot", "lt", "gt", "apos", "middot",
    "mdash", "ndash", "hellip", "laquo", "raquo", "copy", "reg", "trade",
}

ENTITY_NAME_RE = re.compile(r"&[a-zA-Z]+;")
ENTITY_RE = re.compile(r"&#\d+;")
URL_RE = re.compile(r"https?://\S+|www\.\S+")
NON_LETTER_RE = re.compile(r"[^а-яa-z\s]")
SPACE_RE = re.compile(r"\s+")

# Для тем оставляем существительные, прилагательные и латиницу:
# глаголы и наречия дают шум вроде «сделать», «проверить», «выглядеть».
CONTENT_POS = {"NOUN", "ADJF", "ADJS", "COMP", "PRTF", "PRTS", "LATN"}


def load_stopwords() -> set[str]:
    """Русские стоп-слова лежат в репозитории — NLTK-загрузка не нужна."""
    if STOPWORDS_PATH.exists():
        words = {
            line.strip().lower()
            for line in STOPWORDS_PATH.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        }

        if words:
            return words

    return set(FALLBACK_STOPWORDS)


STOPWORDS = load_stopwords() | CUSTOM_STOPWORDS
MORPH = pymorphy3.MorphAnalyzer()


def clean_html_artifacts(text: str) -> str:
    """Удаляет HTML-теги, entities, URL и нормализует пробелы."""
    if not isinstance(text, str):
        return ""

    text = unicodedata.normalize("NFKC", text)
    text = BeautifulSoup(text, "html.parser").get_text(separator=" ")
    text = ENTITY_NAME_RE.sub(" ", text)
    text = ENTITY_RE.sub(" ", text)
    text = text.replace("\xa0", " ")
    text = URL_RE.sub(" ", text)
    text = re.sub(r"\b\w\b", " ", text)

    return SPACE_RE.sub(" ", text).strip()


@lru_cache(maxsize=100_000)
def normalize_token(token: str) -> tuple[str, str]:
    parsed = MORPH.parse(token)[0]

    return parsed.normal_form, str(parsed.tag.POS or "")


def preprocess_text(text: str) -> str:
    if not isinstance(text, str) or not text.strip():
        return ""

    text = clean_html_artifacts(text).lower().replace("ё", "е")
    text = NON_LETTER_RE.sub(" ", text)

    lemmas = []

    for token in text.split():
        if len(token) < 3 or token in STOPWORDS:
            continue

        lemma, part_of_speech = normalize_token(token)

        if part_of_speech not in CONTENT_POS:
            continue

        lemma = lemma.lower().replace("ё", "е")

        if len(lemma) < 3 or lemma in STOPWORDS:
            continue

        lemmas.append(lemma)

    return " ".join(lemmas)


def _read_source(source: str) -> pd.DataFrame:
    config = SOURCES[source]
    path = DATA_DIR / config["file"]

    if not path.exists():
        raise FileNotFoundError(
            f"Нет файла {path}. Для отзывов сначала выполните "
            f"'python prepare_reviews.py'."
        )

    dataframe = pd.read_csv(path, dtype=str, keep_default_na=False)

    columns = [column for column in config["columns"] if column in dataframe.columns]

    if not columns:
        raise ValueError(
            f"В {path.name} нет ни одной из колонок {config['columns']}. "
            f"Есть: {list(dataframe.columns)}"
        )

    dataframe = dataframe.copy()
    dataframe["raw_text"] = dataframe[columns].apply(
        lambda row: " ".join(
            str(value).strip() for value in row if str(value).strip()
        ),
        axis=1,
    )
    dataframe["title"] = dataframe[config["title"]].fillna("").astype(str).str.strip()
    dataframe["source"] = source

    return dataframe


def load_source(source: str, limit: int | None = None) -> pd.DataFrame:
    dataframe = _read_source(source)

    dataframe = dataframe[
        dataframe["raw_text"].str.strip().astype(bool)
    ].drop_duplicates(subset=["raw_text"])

    dataframe = dataframe.reset_index(drop=True)
    dataframe["doc_id"] = [
        f"{source}_{index:04d}" for index in range(len(dataframe))
    ]

    dataframe["clean_text"] = dataframe["raw_text"].map(preprocess_text)
    dataframe = dataframe[dataframe["clean_text"].str.strip().astype(bool)]
    dataframe = dataframe.reset_index(drop=True)

    if limit is not None:
        dataframe = dataframe.head(limit).reset_index(drop=True)

    dataframe["tokens"] = dataframe["clean_text"].str.split()

    print(
        f"  {source}: {len(dataframe)} документов "
        f"(средняя длина {dataframe['tokens'].map(len).mean():.1f} токенов)"
    )

    return dataframe[["doc_id", "source", "title", "raw_text", "clean_text", "tokens"]]


def load_dataset(
    name: str,
    limit: int | None = None,
    seed: int = 42,
) -> pd.DataFrame:
    """Загружает news/products/reviews/mixed.

    Для mixed limit применяется к каждому источнику, после чего строки
    детерминированно перемешиваются случайным состоянием seed.
    """
    if name not in DATASET_CHOICES:
        raise ValueError(f"Неизвестный датасет: {name}")

    if name == "mixed":
        frames = [
            load_source(source, limit=limit)
            for source in SOURCES
        ]
        dataframe = pd.concat(frames, ignore_index=True)
        dataframe = dataframe.sample(frac=1.0, random_state=seed)

        return dataframe.reset_index(drop=True)

    return load_source(name, limit=limit)


def dataset_stats(dataframe: pd.DataFrame) -> dict[str, int]:
    return {
        str(source): int(count)
        for source, count in dataframe["source"].value_counts().sort_index().items()
    }


if __name__ == "__main__":
    # Небольшая самопроверка: python preprocess.py news
    import sys

    dataset = sys.argv[1] if len(sys.argv) > 1 else "news"
    frame = load_dataset(dataset, limit=5)
    print(json.dumps(dataset_stats(frame), ensure_ascii=False, indent=2))
    print(frame[["doc_id", "title", "clean_text"]].to_string())
