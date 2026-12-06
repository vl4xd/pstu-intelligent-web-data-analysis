"""Исключения приложения."""


class WikimediaError(Exception):
    """Базовая ошибка приложения."""


class NetworkError(WikimediaError):
    """Проблемы с подключением к серверу."""


class ServerUnavailableError(WikimediaError):
    """Сервер временно недоступен."""


class RateLimitError(WikimediaError):
    """Превышено ограничение запросов."""


class APIError(WikimediaError):
    """Ошибка, возвращённая Wikimedia API."""


class InvalidResponseError(WikimediaError):
    """Некорректный ответ API."""


class ArticleNotFoundError(WikimediaError):
    """Статья не найдена."""


class WikidataError(WikimediaError):
    """Ошибка при обращении к Викиданным."""


class WiktionaryError(WikimediaError):
    """Ошибка при обращении к Викисловарю."""


class TranslationError(WikimediaError):
    """Ошибка машинного перевода."""
