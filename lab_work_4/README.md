# Лабораторная работа №4: предварительная обработка и первичный анализ веб-данных

**Автор:** Платонов Владислав, АСУ8-25-1м

## 1. Что реализовано

| Требование задания | Реализация |
|---|---|
| Scrapy-проект с двумя пауками | `NewsSpider` (Habr, SSR) и `EcommerceSpider` (Oxylabs Sandbox, React/Next.js, Playwright) |
| Минимум 100 записей каждым пауком | 100 новостей и 100 товаров, все записи уникальны |
| `CleaningPipeline` (ftfy, strip, lower) | ftfy + strip + схлопывание пробелов; `lower` вынесен в служебное поле `search_text` |
| `DuplicationPipeline` | URL без фрагмента, `product_id`, хэш содержимого, нормализованное название |
| `ValidationPipeline` | Проверка обязательных полей `title` и `url` |
| Retry для HTTP 429/503, логирование | `RETRY_HTTP_CODES`, `RETRY_TIMES`, `LOG_FILE = logs/scrapy.log` |
| CLI `run_spider.py` | `--spider`, `--keywords`, `--limit`, `--output`, плюс `--days`, `--category`, `--stores` |
| Экспорт в JSON и CSV | По умолчанию пишутся оба файла в `data/exports/` |
| Item Loaders | `NewsItemLoader` и `ProductItemLoader` |
| Опционально: Docker, Anti-Captcha, Redis | Не реализовывались (в задании помечены как опциональные) |

## 2. Источники данных

| Паук | Источник | Тип сайта | Записей |
|---|---|---|---:|
| `news` | https://habr.com/ru/articles/ | SSR (готовый HTML) | 100 |
| `ecommerce` | https://sandbox.oxylabs.io/products | SPA на React/Next.js, рендеринг через Playwright | 100 |

**Почему заменён SauceDemo.** Демо-магазин SauceDemo физически содержит 6 товаров. В предыдущей версии 100 записей получались повторением одних и тех же карточек, а URL вида `...#product-{index}` мешал дедупликации: на 100 записей приходилось 21 уникальное название. SauceDemo заменён на каталог Oxylabs Scraping Sandbox: 3000 товаров, 94 страницы по 32 карточки, реальные страницы `/products/<id>`.

**Правовая сторона.** Oxylabs Sandbox создан специально для практики скрапинга: на каждой странице есть уведомление, что данные вымышленные и предназначены для обучения, `robots.txt` возвращает 404 (ограничений нет). Habr — публичные страницы статей, `ROBOTSTXT_OBEY = True`, задержка между запросами 1 с со случайным разбросом, не более 2 параллельных запросов к домену.

**Про Playwright.** Каталог — React/Next.js: страница гидрируется клиентским JS, изображения подгружаются лениво. Playwright открывает страницу как браузер, прокручивает её и отдаёт уже отрендеренный DOM; без этого часть карточек отдаёт `data:`-заглушки вместо URL картинок.

**Данные вымышленные.** Названия, цены и описания товаров сгенерированы самим sandbox; картинки — жанровые иллюстрации источника (15 файлов), а не фотографии конкретных товаров.

## 3. Структура проекта

```text
lab_work_4/
├── scrapy.cfg
├── requirements.txt
├── README.md
├── run_spider.py
├── .gitignore
├── data/
│   └── exports/
│       ├── news_final.json
│       ├── news_final.csv
│       ├── ecommerce_final.json
│       └── ecommerce_final.csv
├── logs/
├── tools/
│   └── validate_dataset.py
├── web_data_lab/
│   ├── __init__.py
│   ├── items.py
│   ├── settings.py
│   ├── pipelines.py
│   ├── middlewares.py
│   ├── spiders/
│   │   ├── __init__.py
│   │   ├── news_spider.py
│   │   └── ecommerce_spider.py
│   ├── loaders/
│   │   ├── __init__.py
│   │   └── item_loaders.py
│   └── utils/
│       ├── __init__.py
│       ├── dates.py
│       ├── text_cleaner.py
│       └── validators.py
└── tests/
    ├── test_items.py
    ├── test_loaders.py
    ├── test_pipelines.py
    ├── test_spiders.py
    ├── test_utils.py
    └── test_cli.py
```

## 4. Обработка данных

### 4.1. `CleaningPipeline`

- `ftfy.fix_text()` исправляет битые кодировки;
- `strip()` и схлопывание повторных пробелов/переносов;
- **регистр `title`, `summary` и `description` не меняется**: «ПНИПУ» остаётся «ПНИПУ»;
- нижний регистр применяется только к служебному полю `search_text`, по которому работает поиск и фильтрация по ключевым словам.

### 4.2. `DuplicationPipeline`

Запись отбрасывается, если совпал хотя бы один признак:

1. URL без фрагмента и завершающего слэша;
2. `product_id` (число из `/products/<id>`);
3. хэш содержимого `sha1(title + price + image)`;
4. нормализованное название (регистр, `ё → е`, пунктуация, пробелы).

Счётчик отброшенных дубликатов пишется в статистику Scrapy (`duplicates/dropped`). Дедупликация работает и в пауке (паук не считает повтором уже собранное название), и в pipeline как страховка.

### 4.3. `ValidationPipeline`

Требует непустые `title` и `url`; остальные поля могут отсутствовать.

### 4.4. Item Loaders

`NewsItemLoader` склеивает абзацы summary через пробел, `ProductItemLoader` собирает жанры в `category` через запятую. Оба лоадера обрезают пробелы на входе.

## 5. Установка

Требуется Python 3.12+.

```bash
git clone -b lab-work-4 https://github.com/vl4xd/pstu-intelligent-web-data-analysis.git
cd pstu-intelligent-web-data-analysis/lab_work_4

python -m venv .venv
source .venv/Scripts/activate    # Git Bash на Windows
pip install -r requirements.txt

python -m playwright install chromium
```

В Linux/WSL Chromium требует системных библиотек:

```bash
python -m playwright install-deps chromium
```

Если браузер не запускается с ошибкой про `libnspr4.so` — это как раз недостающие системные зависимости, лечится командой выше (нужны права root/sudo).

Проверить окружение и браузер можно так:

```bash
python -c "from playwright.sync_api import sync_playwright; p=sync_playwright().start(); b=p.chromium.launch(); print(b.version); b.close(); p.stop()"
```

## 6. Запуск

### 6.1. Новости Habr

```bash
python run_spider.py --spider news --limit 100
```

```text
Готово: собрано уникальных записей — 100
  data/exports/news_final.json
  data/exports/news_final.csv
```

### 6.2. Товары Oxylabs Sandbox

```bash
python run_spider.py --spider ecommerce --limit 100
```

```text
Готово: собрано уникальных записей — 100
  data/exports/ecommerce_final.json
  data/exports/ecommerce_final.csv
```

### 6.3. Параметры CLI

| Аргумент | По умолчанию | Назначение |
|---|---|---|
| `--spider` | обязателен | `news` или `ecommerce` |
| `--keywords` | `""` | Слова через запятую, поиск без учёта регистра по названию и описанию/жанрам |
| `--limit` | `100` | Сколько **уникальных** записей собрать |
| `--days` | нет | Только новости не старше N дней (проверяется `published_at`) |
| `--category` | `""` | Категория каталога товаров, например `nintendo`, `pc`, `playstation-platform` |
| `--stores` | `""` | Оставлен для совместимости с примером из лекции; у источника один каталог, аргумент игнорируется с предупреждением |
| `--output` | нет | Один файл `.json` или `.csv`; без него пишутся оба файла в `data/exports/` |

Примеры:

```bash
# Новости за неделю по ключевым словам
python run_spider.py --spider news --keywords "python,ПНИПУ" --days 7 --limit 100

# Товары категории Nintendo в отдельный CSV
python run_spider.py --spider ecommerce --category nintendo --limit 100 --output data/exports/nintendo.csv
```

### 6.4. Коды возврата

| Код | Когда |
|---:|---|
| `0` | Записи собраны, файлы созданы и не пусты |
| `1` | Собрано 0 записей, файл не создан/пуст или упал запуск паука |
| `2` | Ошибка аргументов CLI (`argparse`) |

Поэтому падение браузера или блокировка сайта больше не выглядят как успешный запуск: раньше создавался пустой JSON и код был `0`, теперь — сообщение в stderr и код `1`.

## 7. Результаты

Проверка выполняется скриптом `tools/validate_dataset.py`:

```bash
python tools/validate_dataset.py
```

| Показатель | `news` | `ecommerce` |
|---|---:|---:|
| Записей | 100 | 100 |
| Уникальных названий | 100 | 100 |
| Уникальных URL | 100 | 100 |
| Уникальных `product_id` | — | 100 |
| Пустых `summary` / `description` | 0 | 0 |
| Названий в нижнем регистре | 0 | 0 |

Дополнительно по товарам:

- 100 уникальных комбинаций `title + image` и `title + price`;
- 15 уникальных картинок (жанровые иллюстрации источника, см. ограничения);
- средняя длина описания — 629 символов, пустых описаний нет;
- цена от 57.99 до 92.99 EUR, средняя 87.02;
- наличие: 50 «In stock» и 50 «Out of Stock».

По новостям: 83 разных автора, 0 пустых summary; у 2 из 100 summary заканчивается на «...» — это особенность превью на Habr, а не обрезка пауком.

Пример записи товара:

```json
{
  "title": "The Legend of Zelda: Ocarina of Time",
  "url": "https://sandbox.oxylabs.io/products/1",
  "product_id": "1",
  "source": "Oxylabs Sandbox",
  "category": "Action Adventure, Fantasy",
  "price": 91.99,
  "currency": "EUR",
  "availability": "In stock",
  "description": "As a young boy, Link is tricked by Ganondorf…",
  "image": "https://sandbox.oxylabs.io/assets/action-adventure.svg",
  "collected_at": "2026-12-06T17:45:00+00:00",
  "search_text": "the legend of zelda: ocarina of time as a young boy, link is tricked…"
}
```

## 8. Тестирование

```bash
python -m pytest -q
```

```text
57 passed
```

Покрыто:

- очистка текста и сохранение регистра, `search_text` в нижнем регистре;
- дедупликация по URL с фрагментом, `product_id`, названию и хэшу содержимого;
- валидация обязательных полей;
- парсинг карточек товара (цена, наличие, жанры, описание, картинка);
- `srcset` вместо `data:`-заглушки ленивой загрузки;
- фильтр по ключевым словам и по `--days`;
- CLI: параметры, значения по умолчанию, `--limit`, `--output`, JSON+CSV;
- пустой результат даёт код `1`, успешный — `0`;
- парсинг цены `91,99 €` и `1 234,56 €`.

## 9. Исправления по замечаниям рецензии

| Замечание | Что сделано |
|---|---|
| 100 записей, но 21 уникальное название | Источник заменён на каталог с 3000 товарами; у паука дедупликация по названию и `product_id`; 100 из 100 уникальны |
| URL `#product-{index}` не отсекал дубликаты | Синтетические URL удалены; используются реальные `/products/<id>`, дедупликация по `product_id` и URL без фрагмента |
| `.lower()` ломал читаемость («ПНИПУ» → «пнипу») | `title`/`summary`/`description` сохраняют регистр; нижний регистр только в `search_text` |
| У всех товаров пустой `description` | Описание берётся из карточки: 0 пустых, в среднем 629 символов |
| `Path('__file__')` в `run_spider.py` | Строка удалена; каталог логов создаётся через `Path("logs")` |
| Нет `--days`, `--category`, `--stores` | Добавлены; `--stores` явно описан как неактуальный для одного источника |
| Нет CSV по новостям | Оба паука пишут JSON и CSV по умолчанию; итоговые файлы в `data/exports/` |
| Тестовые JSON в репозитории | `data/raw/` и промежуточные файлы удалены, оставлен один итоговый набор на паука |
| Предупреждения Scrapy | `DOWNLOAD_DELAY_JITTER` вместо `RANDOMIZE_DOWNLOAD_DELAY`, `FEEDS mode="overwrite"` вместо `overwrite`, сигнатуры middleware/pipelines без аргумента `spider` (Scrapy 2.20) |
| Падение браузера давало код 0 и пустой JSON | Пустой результат или отсутствие файла дают код `1`; errback логирует сбой и закрывает паука |
| Тесты не покрывали новые случаи | 57 тестов, включая дедупликацию карточек, пустой результат и CLI `--limit` |
| README без реальных цифр | Цифры выше получены прогоном `validate_dataset.py` на итоговых файлах |

## 10. Ограничения

- **Картинки товаров** — 15 жанровых иллюстраций sandbox, а не уникальные фотографии: источник не содержит обложек. Уникальность набора обеспечивается названиями, URL и `product_id`.
- **Рейтинг** в карточке показан только звёздами без числового значения, поэтому поле `rating` остаётся пустым.
- Данные sandbox вымышленные; цены и описания не отражают реальный рынок.
- Habr и sandbox могут менять разметку или ограничивать частоту запросов; при изменениях потребуется обновить селекторы.
- `--stores` не фильтрует: у ecommerce-паука один источник.
- Для Playwright нужен установленный Chromium и системные библиотеки (см. раздел 5).

## 11. Вывод

В работе реализована система сбора и предварительной обработки веб-данных на Scrapy 2.20 с двумя пауками: SSR-новости Habr и SPA-каталог на React/Next.js, который рендерится Playwright. Данные проходят очистку от битых кодировок и лишних пробелов, дедупликацию по реальным идентификаторам и валидацию обязательных полей. Итоговый набор — 200 записей (100 новостей и 100 товаров), все названия и URL уникальны, пустых описаний нет. Экспорт выполняется в JSON и CSV, CLI поддерживает ограничение выборки, ключевые слова, период, категорию и выбор формата; ошибочные запуски завершаются ненулевым кодом.
