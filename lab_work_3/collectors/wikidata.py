"""Сбор данных из Викиданных (Wikidata) через wbgetentities."""

from __future__ import annotations

import time

import requests

from collectors.exceptions import WikidataError
from config import (
    DEFAULT_DELAY,
    DEFAULT_TIMEOUT,
    MAX_RETRIES,
    WIKIDATA_BATCH_SIZE,
    WIKIDATA_PROPERTIES,
    WIKIDATA_PROPERTY_LABELS,
    build_user_agent,
)
from models.wikidata_entity import WikidataEntity
from utils import strip_html


def _chunks(values: list[str], size: int) -> list[list[str]]:
    return [values[index:index + size] for index in range(0, len(values), size)]


class WikidataCollector:
    """Получает сущности Викиданных по Q-идентификаторам статей."""

    API_URL = "https://www.wikidata.org/w/api.php"

    def __init__(
        self,
        delay: float = DEFAULT_DELAY,
        session: requests.Session | None = None,
        contact: str | None = None,
        languages: tuple[str, ...] = ("ru", "en"),
        properties: tuple[str, ...] = WIKIDATA_PROPERTIES,
    ):
        self.delay = max(0.0, float(delay))
        self.languages = tuple(languages)
        self.properties = tuple(properties)

        self.session = session if session is not None else requests.Session()
        self.session.headers.update(
            {
                "User-Agent": build_user_agent(contact),
                "Accept-Encoding": "gzip",
            }
        )

        self.last_request_time = 0.0
        self.stats = {"requests": 0, "entities": 0}
        self._label_cache: dict[str, str] = {}

    # --- Сеть ----------------------------------------------------------------

    def _wait_before_request(self) -> None:
        elapsed = time.monotonic() - self.last_request_time

        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)

        self.last_request_time = time.monotonic()

    def _request(self, params: dict) -> dict:
        request_params = {
            **params,
            "format": "json",
            "formatversion": 2,
        }

        for attempt in range(MAX_RETRIES):
            self._wait_before_request()

            try:
                response = self.session.get(
                    self.API_URL,
                    params=request_params,
                    timeout=DEFAULT_TIMEOUT,
                )
            except requests.exceptions.Timeout:
                if attempt == MAX_RETRIES - 1:
                    raise WikidataError(
                        "Превышено время ожидания ответа Викиданных."
                    )
                time.sleep(min(2 ** (attempt + 1), 30))
                continue
            except requests.exceptions.ConnectionError:
                if attempt == MAX_RETRIES - 1:
                    raise WikidataError(
                        "Не удалось подключиться к Викиданным."
                    )
                time.sleep(min(2 ** (attempt + 1), 30))
                continue
            except requests.exceptions.RequestException as error:
                raise WikidataError(
                    f"Ошибка HTTP-запроса к Викиданным: {error}"
                ) from error

            self.stats["requests"] += 1
            status = response.status_code

            if status == 429 or status >= 500:
                if attempt == MAX_RETRIES - 1:
                    raise WikidataError(
                        f"Викиданные вернули HTTP {status}."
                    )
                time.sleep(min(5 * (2 ** attempt), 60))
                continue

            try:
                response.raise_for_status()
            except requests.exceptions.HTTPError as error:
                raise WikidataError(
                    f"HTTP-ошибка {status} при обращении к Викиданным."
                ) from error

            try:
                data = response.json()
            except ValueError as error:
                if attempt == MAX_RETRIES - 1:
                    raise WikidataError(
                        "Викиданные вернули некорректный JSON."
                    ) from error
                time.sleep(min(2 ** (attempt + 1), 30))
                continue

            if "error" in data:
                error_code = data["error"].get("code", "unknown")

                if error_code in ("maxlag", "ratelimited"):
                    if attempt == MAX_RETRIES - 1:
                        raise WikidataError(
                            f"Ограничение Wikidata API: {error_code}."
                        )
                    time.sleep(min(5 * (2 ** attempt), 60))
                    continue

                raise WikidataError(
                    f"Ошибка Wikidata API: {error_code}."
                )

            return data

        raise WikidataError("Не удалось выполнить запрос к Викиданным.")

    # --- Разбор сущностей ----------------------------------------------------

    def _pick(self, mapping: dict) -> str:
        for language in self.languages:
            item = mapping.get(language)

            if isinstance(item, dict) and item.get("value"):
                return item["value"]

        return ""

    def _fetch_labels(self, qids: set[str]) -> None:
        """Подтягивает подписи связанных сущностей (страна, класс и т.п.)."""

        missing = [
            qid for qid in sorted(qids)
            if qid and qid not in self._label_cache
        ]

        for chunk in _chunks(missing, WIKIDATA_BATCH_SIZE):
            if not chunk:
                continue

            try:
                data = self._request(
                    {
                        "action": "wbgetentities",
                        "ids": "|".join(chunk),
                        "props": "labels",
                        "languages": "|".join(self.languages),
                    }
                )
            except WikidataError as error:
                print(
                    f"[ПРЕДУПРЕЖДЕНИЕ] Не удалось получить подписи "
                    f"Викиданных: {error}"
                )
                return

            entities = data.get("entities") or {}

            for qid, entity in entities.items():
                if not isinstance(entity, dict) or entity.get("missing"):
                    continue

                label = self._pick(entity.get("labels") or {})

                if label:
                    self._label_cache[qid] = label

    def _parse_value(self, value, value_type: str) -> dict | None:
        if value is None:
            return None

        if value_type == "wikibase-entityid":
            qid = value.get("id") if isinstance(value, dict) else None

            if not qid:
                return None

            return {
                "type": "entity",
                "id": qid,
                "label": self._label_cache.get(qid),
            }

        if value_type == "time" and isinstance(value, dict):
            raw_time = str(value.get("time", ""))
            precision = value.get("precision")
            year = raw_time[1:5] if len(raw_time) >= 5 else ""
            result = {"type": "time", "year": year, "precision": precision}

            if precision and precision >= 11 and len(raw_time) >= 11:
                result["date"] = raw_time[1:11]

            return result

        if value_type == "monolingualtext" and isinstance(value, dict):
            return {
                "type": "text",
                "value": strip_html(value.get("text", "")),
                "language": value.get("language", ""),
            }

        if value_type == "quantity" and isinstance(value, dict):
            amount = str(value.get("amount", "")).lstrip("+")

            return {
                "type": "quantity",
                "value": amount,
                "unit": value.get("unit", ""),
            }

        if value_type == "globecoordinate" and isinstance(value, dict):
            return {
                "type": "coordinate",
                "value": f"{value.get('latitude')},{value.get('longitude')}",
            }

        if value_type in ("string", "url"):
            return {"type": value_type, "value": strip_html(str(value))}

        if isinstance(value, (str, int, float)):
            return {"type": value_type or "string", "value": str(value)}

        return None

    def _parse_entity(self, qid: str, entity: dict) -> WikidataEntity:
        claims: dict = {}

        for prop in self.properties:
            prop_claims = (entity.get("claims") or {}).get(prop) or []
            values: list[dict] = []

            for claim in prop_claims:
                snak = claim.get("mainsnak") or {}

                if snak.get("snaktype") != "value":
                    continue

                datavalue = snak.get("datavalue") or {}
                parsed = self._parse_value(
                    datavalue.get("value"), datavalue.get("type", "")
                )

                if parsed is not None:
                    values.append(parsed)

            if values:
                claims[prop] = {
                    "label": WIKIDATA_PROPERTY_LABELS.get(prop, prop),
                    "values": values,
                }

        instance_of = [
            item.get("label") or item.get("id")
            for item in claims.get("P31", {}).get("values", [])
            if item.get("label") or item.get("id")
        ]

        aliases: list[str] = []

        for language in self.languages:
            for alias in (entity.get("aliases") or {}).get(language, []) or []:
                value = alias.get("value")

                if value and value not in aliases:
                    aliases.append(value)

        return WikidataEntity(
            qid=qid,
            label=self._pick(entity.get("labels") or {}),
            description=self._pick(entity.get("descriptions") or {}),
            aliases=aliases[:10],
            instance_of=instance_of,
            claims=claims,
            sitelinks_count=len(entity.get("sitelinks") or {}),
            url=f"https://www.wikidata.org/wiki/{qid}",
        )

    # --- Публичный интерфейс -------------------------------------------------

    def get_entities(self, qids: list[str]) -> dict[str, dict]:
        """Возвращает разобранные сущности по списку Q-идентификаторов."""

        unique = [
            qid for qid in dict.fromkeys(qids)
            if qid and isinstance(qid, str) and qid.startswith("Q")
        ]

        if not unique:
            return {}

        raw: dict[str, dict] = {}

        for chunk in _chunks(unique, WIKIDATA_BATCH_SIZE):
            data = self._request(
                {
                    "action": "wbgetentities",
                    "ids": "|".join(chunk),
                    "props": "labels|descriptions|aliases|claims|sitelinks",
                    "languages": "|".join(self.languages),
                }
            )

            entities = data.get("entities") or {}

            if isinstance(entities, list):
                entities = {
                    item.get("id"): item for item in entities if item.get("id")
                }

            for qid, entity in entities.items():
                if isinstance(entity, dict) and not entity.get("missing"):
                    raw[qid] = entity

        referenced: set[str] = set()

        for entity in raw.values():
            for prop in self.properties:
                for claim in (entity.get("claims") or {}).get(prop) or []:
                    datavalue = (claim.get("mainsnak") or {}).get(
                        "datavalue"
                    ) or {}

                    if datavalue.get("type") != "wikibase-entityid":
                        continue

                    value = datavalue.get("value") or {}
                    ref_id = value.get("id")

                    if ref_id:
                        referenced.add(ref_id)

        self._fetch_labels(referenced)

        result = {
            qid: self._parse_entity(qid, entity).to_dict()
            for qid, entity in raw.items()
        }

        self.stats["entities"] = len(result)

        return result

    def collect_for_articles(self, articles: list) -> dict[str, dict]:
        """Дополняет статьи данными Викиданных и возвращает словарь QID."""

        qids = [article.qid for article in articles if article.qid]
        entities = self.get_entities(qids)

        for article in articles:
            article.wikidata = entities.get(article.qid) if article.qid else None

        print(
            f"[ВИКИДАННЫЕ] Получено сущностей: {len(entities)} "
            f"из {len(qids)}"
        )

        return entities
