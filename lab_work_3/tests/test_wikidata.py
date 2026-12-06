"""Тесты Викиданных: разбор сущностей через wbgetentities."""

from __future__ import annotations

from collectors.wikidata import WikidataCollector
from tests.helpers import FakeResponse, FakeSession


def entity_payload() -> dict:
    return {
        "labels": {"ru": {"language": "ru", "value": "Искусственный интеллект"}},
        "descriptions": {
            "ru": {"language": "ru", "value": "область информатики"}
        },
        "aliases": {"ru": [{"language": "ru", "value": "ИИ"}]},
        "claims": {
            "P31": [
                {
                    "mainsnak": {
                        "snaktype": "value",
                        "datavalue": {
                            "type": "wikibase-entityid",
                            "value": {"id": "Q11862829"},
                        },
                    }
                }
            ],
            "P571": [
                {
                    "mainsnak": {
                        "snaktype": "value",
                        "datavalue": {
                            "type": "time",
                            "value": {
                                "time": "+1956-00-00T00:00:00Z",
                                "precision": 9,
                            },
                        },
                    }
                }
            ],
            "P856": [
                {
                    "mainsnak": {
                        "snaktype": "value",
                        "datavalue": {
                            "type": "string",
                            "value": "https://example.org",
                        },
                    }
                }
            ],
        },
        "sitelinks": {"ruwiki": {"title": "Искусственный интеллект"}},
    }


def test_parse_entity() -> None:
    collector = WikidataCollector(delay=0, session=FakeSession([]))
    collector._label_cache["Q11862829"] = "научная дисциплина"

    result = collector._parse_entity("Q11660", entity_payload()).to_dict()

    assert result["label"] == "Искусственный интеллект"
    assert result["description"] == "область информатики"
    assert result["aliases"] == ["ИИ"]
    assert result["instance_of"] == ["научная дисциплина"]
    assert result["claims"]["P571"]["values"][0]["year"] == "1956"
    assert result["sitelinks_count"] == 1
    assert result["url"] == "https://www.wikidata.org/wiki/Q11660"


def test_get_entities_resolves_labels() -> None:
    def handler(url, params):
        props = params.get("props", "")

        if props == "labels":
            ids = params.get("ids", "").split("|")

            return FakeResponse(
                {
                    "entities": {
                        qid: {
                            "id": qid,
                            "labels": {"ru": {"value": "научная дисциплина"}},
                        }
                        for qid in ids
                    }
                }
            )

        return FakeResponse(
            {"entities": {"Q11660": {"id": "Q11660", **entity_payload()}}}
        )

    session = FakeSession(handler=handler)
    collector = WikidataCollector(delay=0, session=session)
    entities = collector.get_entities(["Q11660"])

    assert entities["Q11660"]["instance_of"] == ["научная дисциплина"]
    assert entities["Q11660"]["claims"]["P31"]["label"] == "instance of"
    assert len(session.calls) == 2
