"""Общая конфигурация проекта Wikimedia Data Collector.

Модуль собирает в одном месте значения, которые раньше были
разбросаны по коду: контакт для User-Agent, задержки, лимиты,
пути к результатам и коды возврата.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "WikimediaLab3"
APP_VERSION = "2.0"

# --- Сетевые параметры -------------------------------------------------------

DEFAULT_LANGUAGE = "ru"
DEFAULT_DELAY = 0.3
DEFAULT_TIMEOUT = (10.0, 30.0)
MAX_RETRIES = 5

# --- Лимиты сбора ------------------------------------------------------------

DEFAULT_LIMIT = 30
DEFAULT_IMAGES_LIMIT = 3
DEFAULT_SEED_LIMIT = 50
DEFAULT_MAX_LINKS = 2000

# Сколько статей обязана содержать выборка по условию задания.
MIN_GRAPH_NODES = 30

# --- Викиданные и Викисловарь ------------------------------------------------

WIKIDATA_BATCH_SIZE = 50
WIKTIONARY_BATCH_SIZE = 50
WIKTIONARY_MAX_DEFINITIONS = 5

WIKIDATA_PROPERTIES = (
    "P31",    # instance of
    "P279",   # subclass of
    "P17",    # country
    "P571",   # inception
    "P856",   # official website
    "P361",   # part of
    "P106",   # occupation
    "P452",   # industry
)

WIKIDATA_PROPERTY_LABELS = {
    "P31": "instance of",
    "P279": "subclass of",
    "P17": "country",
    "P571": "inception",
    "P856": "official website",
    "P361": "part of",
    "P106": "occupation",
    "P452": "industry",
}

# --- Перевод -----------------------------------------------------------------

DEFAULT_TRANSLATION_LANGUAGES = ("en", "de", "fr")
DEFAULT_TRANSLATE_CHARS = 2000
TRANSLATE_CHUNK_SIZE = 4500

# --- Коды возврата -----------------------------------------------------------

EXIT_OK = 0
EXIT_POTD_ERROR = 1
EXIT_USAGE = 2
EXIT_PARTIAL = 3
EXIT_FATAL = 4

# --- Контакт для User-Agent --------------------------------------------------

CONTACT_ENV_VAR = "WIKIMEDIA_CONTACT"
FALLBACK_CONTACT = "student project; set WIKIMEDIA_CONTACT"


@dataclass(frozen=True)
class ContactInfo:
    """Контакт, который попадает в User-Agent, и предупреждение о нём."""

    value: str
    warning: str | None = None


def resolve_contact() -> ContactInfo:
    """Возвращает контакт из переменной окружения.

    Заглушек с примером адреса в проекте больше нет:
    если переменная не задана, используется служебная строка и
    выводится предупреждение.
    """

    raw = (os.getenv(CONTACT_ENV_VAR) or "").strip()

    if raw:
        return ContactInfo(raw)

    return ContactInfo(
        FALLBACK_CONTACT,
        (
            f"Переменная окружения {CONTACT_ENV_VAR} не задана. "
            "В User-Agent будет указано служебное значение. "
            "Для корректной работы с Wikimedia задайте контакт, например: "
            f'set {CONTACT_ENV_VAR}=you@example.org '
            f'(PowerShell: $env:{CONTACT_ENV_VAR}="you@example.org").'
        ),
    )


def build_user_agent(contact: str | None = None) -> str:
    """Собирает строку User-Agent в едином формате."""

    value = contact if contact is not None else resolve_contact().value

    return f"{APP_NAME}/{APP_VERSION} ({value})"


@dataclass(frozen=True)
class OutputPaths:
    """Все пути результата выводятся из одного аргумента --output."""

    dataset: Path
    root: Path
    graph_html: Path
    graph_dot: Path
    cache_dir: Path
    potd_dir: Path

    @classmethod
    def from_output(cls, output: str | Path) -> "OutputPaths":
        dataset = Path(output).expanduser()

        # Если передан каталог, итоговый JSON создаётся внутри него.
        if dataset.suffix.lower() != ".json":
            dataset = dataset / "wikimedia.json"

        root = dataset.parent

        if str(root) == "":
            root = Path(".")

        return cls(
            dataset=dataset,
            root=root,
            graph_html=root / "graph.html",
            graph_dot=root / "graph.dot",
            cache_dir=root / ".cache",
            potd_dir=root / "potd",
        )
