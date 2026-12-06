"""Работа с датами публикаций."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


def parse_iso_datetime(value) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None

    normalized = value.strip().replace("Z", "+00:00")

    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)

    return parsed


def is_older_than_days(value, days: int | None, now: datetime | None = None) -> bool:
    """True, если дата старше days дней. Неразборчивая дата не отбрасывается."""
    if not days:
        return False

    parsed = parse_iso_datetime(value)

    if parsed is None:
        return False

    moment = now or datetime.now(timezone.utc)

    return parsed < moment - timedelta(days=int(days))
