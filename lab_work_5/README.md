# Лабораторная работа №5: тематическое моделирование веб-данных

**Автор:** Платонов Владислав, АСУ8-25-1м

📄 Полный отчёт с таблицами тем и графиками: [REPORT.md](REPORT.md)

## 1. Что реализовано

| Требование задания | Реализация |
|---|---|
| Пайплайн тематического моделирования | HTML-очистка → лемматизация → стоп-слова → векторизация → LDA/NMF → coherence → визуализация |
| LDA и NMF | LDA на `CountVectorizer`, NMF на `TfidfVectorizer` |
| Два датасета 200+ документов | 300 новостей Habr, 300 описаний товаров PochtaMarket |
| Товары с отзывами | 300 товаров Perekrestok с отзывами (в среднем 3.7 отзыва на товар) |
| `mixed` и `--compare` | Объединённый корпус из 900 документов, сравнение LDA/NMF |
| Coherence c_v | `gensim.models.coherencemodel`, перебор K 3..20 |
| Визуализации | Топ-слова, график coherence(K), heatmap, распределение документов по темам |
| Ключевые слова с весами | `*_topics.json` и `*_topics.csv` |
| Распределения по документам | Полные `*_doc_topics.csv`/`.json` (не только первые 20) |
| JSON, CSV, PNG | Все три формата для каждого прогона |
| Word clouds | Не реализованы (опциональный пункт) |

## 2. Данные

| Датасет | Источник | Объём | Текстовые поля |
|---|---|---|---|
| `news` | Habr, статьи | 300 | `title`, `summary` |
| `products` | PochtaMarket (HuggingFace `nyuuzyou/PM-products`) | 300 | `name`, `description`, `longDescription` |
| `reviews` | Perekrestok (HuggingFace `lapki/perekrestok-reviews`) | 300 товаров, 3.7 отзыва на товар | `product_name`, `product_category`, `review_text` |
| `mixed` | news + products + reviews | 900 | все источники |

`data/reviews.csv` уже лежит в репозитории. Скрипт `prepare_reviews.py` может
пересобрать его потоковым чтением исходного JSONL; для запуска ЛР скачивание
не требуется.

Стоп-слова зафиксированы в `data/stopwords_ru.txt` (русский список + HTML-мусор),
поэтому NLTK-загрузка и `nltk_data/` не нужны.

## 3. Структура проекта

```text
lab_work_5/
├── main.py                  # CLI
├── preprocess.py            # загрузка, HTML-очистка, лемматизация, POS-фильтр
├── model.py                 # векторизация, LDA/NMF, coherence, поиск K
├── visualize.py             # графики и heatmap
├── prepare_reviews.py       # разовая подготовка data/reviews.csv
├── requirements.txt
├── README.md
├── REPORT.md
├── .gitignore
├── data/
│   ├── news.csv
│   ├── products.csv
│   ├── reviews.csv
│   └── stopwords_ru.txt
├── output/                  # JSON, CSV, PNG
├── tests/
│   ├── test_cli.py
│   ├── test_preprocess.py
│   ├── test_model.py
│   └── test_outputs.py
└── tools/
    └── compare_runs.py      # проверка воспроизводимости
```

## 4. Предобработка

1. **HTML-очистка**: BeautifulSoup, entities, URL, одиночные символы.
2. **Нормализация**: нижний регистр, `ё → е`, только буквы.
3. **Лемматизация** pymorphy3 с кэшем.
4. **POS-фильтр**: остаются существительные, прилагательные, причастия и
   латиница; глаголы/наречия вроде «сделать», «проверить», «выглядеть»
   отсекаются — именно они давали шум в темах.
5. **Стоп-слова**: `data/stopwords_ru.txt` + технический мусор + слова,
   на которые указал преподаватель («первый», «вариант», «сделать», «возможность»).
6. **Векторизация**:
   - LDA: `CountVectorizer(max_df=0.20, min_df=3, max_features=3000)`;
   - NMF: `TfidfVectorizer(max_df=0.25, min_df=3, sublinear_tf=True)`.

## 5. Запуск

Требуется Python 3.12+.

```bash
python -m venv .venv
source .venv/Scripts/activate     # Git Bash на Windows
python -m pip install -r requirements.txt
```

Основные команды:

```bash
# Новости: LDA + NMF при K=10
python main.py --dataset news --method both --topics 10 --compare --output news_both

# Товары: LDA + NMF при K=10
python main.py --dataset products --method both --topics 10 --compare --output products_both

# Смешанный корпус
python main.py --dataset mixed --method both --topics 10 --compare --output mixed_both

# Автоподбор K по coherence
python main.py --dataset news --method lda --topics auto --min-k 3 --max-k 20 --output news_lda_auto
python main.py --dataset news --method nmf --topics auto --min-k 3 --max-k 20 --output news_nmf_auto
```

Ограничение объёма и выбор одного файла:

```bash
python main.py --dataset news --method lda --topics 5 --limit 300 --output news_300
python main.py --dataset mixed --method lda --topics 10 --compare \
    --output /tmp/mixed_run
```

`--limit` для `mixed` применяется к каждому источнику (300 → 900 документов).

## 6. CLI

| Аргумент | Значения | Назначение |
|---|---|---|
| `--dataset` | `news`, `products`, `reviews`, `mixed` | Корпус |
| `--method` | `lda`, `nmf`, `both` | Метод |
| `--topics` | целое ≥ 2 или `auto` | K или автоподбор |
| `--min-k`, `--max-k` | целые | Диапазон автоподбора (по умолчанию 3..20) |
| `--compare` | флаг | Сравнить LDA и NMF, сохранить `comparison.json/csv` |
| `--limit` | целое | Ограничить число документов |
| `--output` | префикс | Куда писать; по умолчанию `output/<dataset>_<method>` |
| `--seed` | целое | Random seed, по умолчанию 42 |
| `--top-words` | целое | Сколько слов на топик |
| `--quiet` | флаг | Без progress bar при `--topics auto` |

Ошибки аргументов обрабатывает `argparse` (код 2, без traceback). Ошибки данных
(нет CSV, пустой словарь) печатаются в stderr и дают код 1. Пути строятся от
каталога проекта, поэтому запускать можно из любого cwd.

## 7. Выходные файлы

Для каждого метода:

| Файл | Содержимое |
|---|---|
| `<prefix>_corpus.csv` | `doc_id`, `source`, `title`, `clean_text`, `token_count` |
| `<prefix>_<method>_topics.json` | Топ-слова с весами, label, coherence, K |
| `<prefix>_<method>_topics.csv` | То же в плоском виде |
| `<prefix>_<method>_doc_topics.csv` | Все документы: dominant_topic, вероятность, `topic_1..K` |
| `<prefix>_<method>_doc_topics.json` | То же в JSON |
| `<prefix>_<method>_words.png` | Бар-чарты топ-слов |
| `<prefix>_<method>_heatmap.png` | Heatmap первых 50 документов |
| `<prefix>_<method>_distribution.png` | Сколько документов в каждом топике |
| `<prefix>_<method>_coherence.png` | График coherence(K) при `--topics auto` |

Плюс `<prefix>_comparison.json/csv` при сравнении и `<prefix>_run.json` с
версиями пакетов, SHA-256 данных, seed, команды и временем.

## 8. Результаты

### 8.1. Сравнение LDA и NMF

| Датасет | LDA (c_v) | NMF (c_v) | Победитель |
|---|---:|---:|---|
| news (K=10) | 0.3789 | **0.4865** | NMF |
| products (K=10) | 0.5223 | **0.5655** | NMF |
| mixed (K=10) | 0.5315 | **0.7581** | NMF |

### 8.2. Автоподбор K (news)

| Метод | K | Coherence |
|---|---:|---:|
| LDA | 5 | 0.3804 |
| NMF | 11 | 0.5007 |

Повторный запуск LDA-auto дал те же K=5 и coherence=0.3804.

### 8.3. Примеры тем NMF (products, K=10)

| № | Топ-слова | Тема |
|---|---|---|
| 1 | зеленый, напиток, вещество | Напитки/состав |
| 2 | размер, женский, сорочка | Женская одежда |
| 3 | открытка, событие, дата | Открытки и праздники |
| 4 | кофе, зерно, арабика | Кофе |
| 5 | набор, коробка, кухонный | Кухонные наборы |
| 6 | комплект, белье, постельный | Постельное бельё |
| 7 | черный, листовой, крупнолистовый | Чай |
| 8 | сковорода, материал, ручка | Посуда |
| 9 | посадка, красочный, корневой | Сад и растения |
| 10 | покрывало, плед, велсофт | Домашний текстиль |

### 8.4. Примеры тем NMF (news, K=10)

| № | Топ-слова | Тема |
|---|---|---|
| 1 | агент, создание, готовый | AI-агенты и разработка |
| 2 | компания, российский, центр | Бизнес и российские компании |
| 3 | модель, ответ, нейросеть | LLM и нейросети |
| 4 | релиз, выпуск, версия | Релизы и обновления |
| 5 | игра, индустрия, игрок | Игровая индустрия |
| 6 | гипотеза, доказательство, риман | Математика и наука |
| 7 | приложение, тест, инструмент | Разработка и тестирование |
| 8 | уязвимость, сервер, память | Безопасность и серверы |
| 9 | максималка, движок, цикл | Разработка/производительность |
| 10 | команда, бизнес, управление | Управление и бизнес |

LDA на новостях остаётся более шумным: на коротких статьях Habr вероятностная
модель смешивает темы. Это честно отражено в отчёте; NMF на TF-IDF даёт
заметно более интерпретируемые топики.

## 9. Воспроизводимость

- `--seed 42` прокинут в LDA/NMF и в `np.random`/`random`.
- `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS` = 1.
- Документы и словарь детерминированы; c_v считается с фиксированным seed.
- `--topics auto` при повторном запуске даёт тот же K.
- В `<prefix>_run.json` сохраняются версии пакетов, SHA-256 входных CSV, seed и команда.

Проверка:

```bash
python main.py --dataset news --method both --topics 10 --compare --output news_both
python main.py --dataset news --method both --topics 10 --compare --output news_both_check
python tools/compare_runs.py output/news_both output/news_both_check
```

Ожидается `OK: прогоны полностью совпадают (K, coherence, топ-слова, топики документов)`.

## 10. Тесты

```bash
python -m pytest -q
```

```text
22 passed
```

Покрыто: CLI (`mixed`, `--limit`, нечисловой `--topics`), препроцессинг,
детерминизм LDA/NMF, загрузка из чужого cwd, сквозной запуск с CSV/JSON/PNG,
отсутствие файла без traceback.

## 11. Исправления по рецензии

| Замечание | Что сделано |
|---|---|
| `--limit 300` из README падал | Добавлен `--limit` (для mixed — на источник) |
| `--dataset mixed` не поддерживался | Добавлен, 900 документов, `--compare` работает |
| `--topics abc` давал traceback | Свой `argparse`-тип, код 2, без traceback |
| Запуск не из корня падал | Все пути от `Path(__file__).parent`; тест из чужого cwd |
| Числа в REPORT не воспроизводились | Seed, однопоточный BLAS, фиксированный c_v, `run.json` с хешами; повторный прогон совпадает |
| K=20 против K=19 | Автоподбор детерминирован: LDA K=5, NMF K=11 в обоих прогонах |
| Темы на новостях шумные | POS-фильтр, расширенные стоп-слова, `max_df=0.20`; NMF-темы интерпретируемы, LDA-ограничение описано |
| Нет CSV | `topics.csv`, `doc_topics.csv`, `corpus.csv`, `comparison.csv` |
| Нет прогресса при auto | `tqdm` с K, score и временем на шаг |
| В репозитории копия ЛР4 и артефакты | `lab_work_4/`, `prepare_products.py`, `nltk_data/` удалены |
| Товары без отзывов | 300 товаров Perekrestok с отзывами (3.7 на товар) |
| Распределения только heatmap 20 doc | Полные `doc_topics.csv/json` + heatmap первых 50 |

## 12. Ограничения

- LDA на коротких новостях даёт более размытые темы, чем NMF; это свойство метода
  и корпуса, а не ошибка пайплайна.
- Товары и отзывы взяты из разных маркетплейсов (PochtaMarket и Perekrestok):
  это два текстовых среза товарной предметной области, а не один и тот же каталог.
- В `mixed` товарные и обзорные тексты количественно доминируют, поэтому при K=10
  большинство топиков — товарные категории; для большего числа новостных тем
  можно увеличить K.
- Названия тем — эвристика по топ-3 словам, а не ручная разметка.
- Word clouds не реализованы (опциональный пункт задания).

## 13. Вывод

Реализован воспроизводимый пайплайн тематического моделирования: предобработка
русских текстов, LDA на счётчиках и NMF на TF-IDF, coherence c_v, автоподбор K,
полные распределения по документам и экспорт JSON/CSV/PNG. На всех трёх корпусах
NMF превосходит LDA по coherence; на новостях NMF даёт 9 из 10 интерпретируемых
тем, LDA остаётся более шумным. CLI поддерживает `mixed`, `--limit`, `--compare`,
`--topics auto`, работает из любого каталога и завершается с понятным кодом.
