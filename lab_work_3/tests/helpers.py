"""Общие заглушки для офлайн-тестов (без сети)."""

from __future__ import annotations

import requests


class FakeResponse:
    """Минимальная замена requests.Response."""

    def __init__(
        self,
        payload: dict | None = None,
        status_code: int = 200,
        content: bytes = b"",
        headers: dict | None = None,
    ):
        self._payload = payload if payload is not None else {}
        self.status_code = status_code
        self.content = content
        self.headers = headers or {}

    def json(self):
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(
                f"HTTP {self.status_code}"
            )


class FakeSession:
    """Заменяет requests.Session в тестах."""

    def __init__(self, responses: list[FakeResponse] | None = None, handler=None):
        self.headers: dict = {}
        self.calls: list[dict] = []
        self._responses = list(responses or [])
        self._handler = handler

    def get(self, url, params=None, timeout=None):
        self.calls.append({"url": url, "params": dict(params or {})})

        if self._handler is not None:
            return self._handler(url, dict(params or {}))

        if not self._responses:
            raise AssertionError(
                "FakeSession исчерпал заранее заданные ответы"
            )

        return self._responses.pop(0)
