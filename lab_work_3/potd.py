"""CLI для получения Picture of the Day."""

from __future__ import annotations

import argparse
import sys

from collectors.potd import PictureOfTheDayCollector, POTDError
from config import EXIT_OK, EXIT_POTD_ERROR, resolve_contact


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="potd.py",
        description="Получение Picture of the Day из Wikimedia Commons",
    )

    parser.add_argument(
        "--output",
        default="output/potd",
        help="Каталог для сохранения изображения и TXT-описания",
    )

    parser.add_argument(
        "--date",
        default=None,
        help="Дата в формате ГГГГ-ММ-ДД (по умолчанию — сегодня)",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError, OSError):
        pass

    parser = build_parser()
    args = parser.parse_args(argv)

    contact = resolve_contact()

    if contact.warning:
        print(f"[ПРЕДУПРЕЖДЕНИЕ] {contact.warning}")

    try:
        collector = PictureOfTheDayCollector(contact=contact.value)
        picture = collector.get_picture(date_str=args.date)
        collector.save_picture(picture, output_dir=args.output)
    except POTDError as error:
        print(f"\n[ОШИБКА] {error}")
        return EXIT_POTD_ERROR
    except KeyboardInterrupt:
        print("\n[ОТМЕНА] Получение Picture of the Day прервано.")
        return 130

    print(
        f"\nPicture of the Day за {picture.get('date')} успешно получено!"
    )

    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
