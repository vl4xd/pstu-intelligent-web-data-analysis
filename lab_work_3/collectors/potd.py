"""Picture of the Day из Wikimedia Commons."""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

from config import DEFAULT_TIMEOUT, MAX_RETRIES, build_user_agent
from utils import first_page, iter_pages, strip_html


class POTDError(Exception):
    """Ошибка получения Picture of the Day."""


class PictureOfTheDayCollector:
    """Получает изображение дня, его описание, автора и лицензию."""

    API_URL = "https://commons.wikimedia.org/w/api.php"

    # Форматы, которые не являются «картинкой дня» в обиходном смысле.
    FORBIDDEN_MIME = {
        "image/svg+xml",
        "image/tiff",
        "image/x-xcf",
        "image/vnd.djvu",
    }
    FORBIDDEN_EXTENSIONS = (
        ".svg",
        ".tif",
        ".tiff",
        ".xcf",
        ".pdf",
        ".djvu",
        ".webm",
        ".ogv",
        ".mp4",
    )
    MIME_EXTENSIONS = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/gif": ".gif",
        "image/webp": ".webp",
        "image/bmp": ".bmp",
    }

    def __init__(
        self,
        session: requests.Session | None = None,
        contact: str | None = None,
    ):
        self.session = session if session is not None else requests.Session()
        self.session.headers.update(
            {
                "User-Agent": build_user_agent(contact),
                "Accept-Encoding": "gzip",
            }
        )

    # --- Сеть ----------------------------------------------------------------

    def _request(self, params: dict) -> dict:
        request_params = {**params, "format": "json", "formatversion": 2}

        for attempt in range(MAX_RETRIES):
            try:
                response = self.session.get(
                    self.API_URL,
                    params=request_params,
                    timeout=DEFAULT_TIMEOUT,
                )
            except (requests.exceptions.Timeout,
                    requests.exceptions.ConnectionError):
                if attempt == MAX_RETRIES - 1:
                    raise POTDError(
                        "Не удалось подключиться к Wikimedia Commons."
                    )
                time.sleep(min(2 ** (attempt + 1), 30))
                continue
            except requests.exceptions.RequestException as error:
                raise POTDError(
                    f"Ошибка обращения к Wikimedia Commons: {error}"
                ) from error

            status = response.status_code

            if status == 429 or status >= 500:
                if attempt == MAX_RETRIES - 1:
                    raise POTDError(
                        f"Wikimedia Commons вернул HTTP {status}."
                    )
                time.sleep(min(5 * (2 ** attempt), 60))
                continue

            try:
                response.raise_for_status()
            except requests.exceptions.HTTPError as error:
                raise POTDError(
                    f"HTTP-ошибка {status} при обращении к Wikimedia Commons."
                ) from error

            try:
                return response.json()
            except ValueError as error:
                if attempt == MAX_RETRIES - 1:
                    raise POTDError(
                        "Wikimedia Commons вернул некорректный JSON."
                    ) from error
                time.sleep(min(2 ** (attempt + 1), 30))
                continue

        raise POTDError(
            "Не удалось выполнить запрос к Wikimedia Commons."
        )

    # --- Данные --------------------------------------------------------------

    @staticmethod
    def _resolve_date(date_str: str | None) -> date:
        if not date_str:
            return date.today()

        try:
            return datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError as error:
            raise POTDError(
                "Неверный формат даты. Ожидается ГГГГ-ММ-ДД."
            ) from error

    def _template_images(self, day: date) -> list[str]:
        """Файлы, перечисленные в шаблоне Template:Potd/<дата>."""

        data = self._request(
            {
                "action": "query",
                "titles": f"Template:Potd/{day.isoformat()}",
                "prop": "images",
                "imlimit": "max",
            }
        )

        pages = iter_pages(data.get("query") or {})
        titles: list[str] = []

        for page in pages:
            for image in page.get("images") or []:
                title = image.get("title")

                if title and title not in titles:
                    titles.append(title)

        return titles

    def _get_image_info(self, image_title: str) -> dict:
        """URL изображения, описание, автор и лицензия."""

        data = self._request(
            {
                "action": "query",
                "titles": image_title,
                "prop": "imageinfo",
                "iiprop": "url|extmetadata|mime|size",
                "iiurlwidth": 960,
            }
        )

        page = first_page(data.get("query") or {})

        if page is None or page.get("missing"):
            raise POTDError(
                f"Файл не найден в Commons: {image_title}"
            )

        image_info = page.get("imageinfo") or []

        if not image_info:
            raise POTDError(
                f"Нет сведений об изображении: {image_title}"
            )

        info = image_info[0]
        metadata = info.get("extmetadata") or {}

        return {
            "title": image_title,
            "image_url": info.get("thumburl") or info.get("url", ""),
            "original_url": info.get("url", ""),
            "description": strip_html(
                (metadata.get("ImageDescription") or {}).get("value", "")
            ),
            "author": strip_html(
                (metadata.get("Artist") or {}).get("value", "")
            ),
            "license": strip_html(
                (metadata.get("LicenseShortName") or {}).get("value", "")
            ),
            "file_page": info.get("descriptionurl", ""),
            "mime": info.get("mime", ""),
            "width": info.get("width"),
            "height": info.get("height"),
        }

    def _is_bitmap(self, picture: dict) -> bool:
        """Отсекает SVG/TIFF/видео, оставляя обычные растровые файлы."""

        title = (picture.get("title") or "").lower()
        mime = (picture.get("mime") or "").lower()

        if title.endswith(self.FORBIDDEN_EXTENSIONS):
            return False

        if mime in self.FORBIDDEN_MIME:
            return False

        if mime:
            return mime.startswith("image/")

        return True

    def get_picture(self, date_str: str | None = None) -> dict:
        """Возвращает данные изображения дня за указанную или текущую дату."""

        day = self._resolve_date(date_str)
        picture: dict | None = None

        # Если шаблон за дату пуст, пробуем предыдущий день.
        for offset in (0, 1):
            current_day = day - timedelta(days=offset)
            candidates = self._template_images(current_day)

            if not candidates:
                continue

            first_candidate: dict | None = None

            for title in candidates[:10]:
                try:
                    info = self._get_image_info(title)
                except POTDError:
                    continue

                if first_candidate is None:
                    first_candidate = info

                if self._is_bitmap(info):
                    info["date"] = current_day.isoformat()
                    return info

            if first_candidate is not None:
                print(
                    "[ПРЕДУПРЕЖДЕНИЕ] Растровый файл не найден, "
                    "используется первый файл шаблона."
                )
                first_candidate["date"] = current_day.isoformat()
                picture = first_candidate
                break

        if picture is None:
            raise POTDError(
                "Не удалось найти Picture of the Day. "
                "Проверьте дату и доступность Commons."
            )

        return picture

    # --- Сохранение ----------------------------------------------------------

    def save_picture(
        self,
        picture: dict,
        output_dir: str | Path = "output/potd",
    ) -> None:
        """Сохраняет изображение и одноимённый TXT с описанием."""

        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        image_url = picture.get("image_url")

        if not image_url:
            raise POTDError("Отсутствует URL изображения.")

        try:
            response = self.session.get(image_url, timeout=DEFAULT_TIMEOUT[1])
            response.raise_for_status()
        except requests.exceptions.RequestException as error:
            raise POTDError(
                f"Ошибка скачивания изображения: {error}"
            ) from error

        content_type = response.headers.get("Content-Type", "")

        if not content_type.startswith("image/"):
            raise POTDError(
                f"Сервер вернул не изображение: {content_type}"
            )

        mime = (picture.get("mime") or content_type.split(";")[0]).lower()
        extension = self.MIME_EXTENSIONS.get(mime)

        if not extension:
            title_extension = Path(picture.get("title", "")).suffix.lower()
            extension = title_extension or ".jpg"

        base_name = "picture_of_the_day"
        image_path = output_path / f"{base_name}{extension}"
        text_path = output_path / f"{base_name}.txt"

        description = picture.get("description") or "Описание отсутствует."

        text_content = (
            f"Picture of the Day\n"
            f"Дата: {picture.get('date') or date.today().isoformat()}\n"
            f"Название: {picture.get('title', '')}\n"
            f"Описание: {description}\n"
            f"Автор: {picture.get('author', '')}\n"
            f"Лицензия: {picture.get('license', '')}\n"
            f"Страница изображения: {picture.get('file_page', '')}\n"
            f"URL изображения: {image_url}\n"
        )

        try:
            image_path.write_bytes(response.content)
            text_path.write_text(text_content, encoding="utf-8")
        except OSError as error:
            raise POTDError(
                f"Ошибка сохранения файлов POTD: {error}"
            ) from error

        print(f"[УСПЕХ] Изображение сохранено: {image_path.resolve()}")
        print(f"[УСПЕХ] Описание сохранено: {text_path.resolve()}")
