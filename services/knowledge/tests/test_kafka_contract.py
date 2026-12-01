import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from referencing import Registry, Resource

from knowledge.app import process_kafka_message
from knowledge.models import Rule

REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = Path(__file__).resolve().parents[1] / "data"
CONTRACTS_DIR = REPO_ROOT / "services" / "coordinator" / "contracts"
FIXTURES_DIR = (
    REPO_ROOT / "services" / "agent" / "src" / "test" / "resources" / "fixtures" / "observations"
)


@dataclass
class _FakeResult:
    rows: list[Any]

    def all(self) -> list[Any]:
        return list(self.rows)


class _RuleCatalogSession:
    def __init__(self, rules: list[Rule]):
        self.rules = rules

    def scalar(self, stmt: Any) -> Any:
        params = stmt.compile().params
        rule_id = next((v for k, v in params.items() if "rule_id" in k), None)
        versions = next((v for k, v in params.items() if "version" in k), None)
        matches = [r for r in self.rules if r.approved and r.status == "active"]
        if rule_id is not None:
            matches = [r for r in matches if r.rule_id == rule_id]
        if versions is not None:
            version_set = set(versions) if isinstance(versions, (list, tuple)) else {versions}
            matches = [r for r in matches if r.version in version_set]
        matches.sort(key=lambda r: -r.version_seq)
        return matches[0] if matches else None

    def scalars(self, *_args: Any, **_kwargs: Any) -> _FakeResult:
        return _FakeResult([r for r in self.rules if r.approved and r.status == "active"])


def _seed_rules() -> list[Rule]:
    rows = json.loads((DATA_DIR / "rules_seed.json").read_text(encoding="utf-8-sig"))
    return [
        Rule(
            rule_id=row["rule_id"],
            version=row["version"],
            version_seq=row["version_seq"],
            title=row["title"],
            severity=row["severity"],
            explanation=row["explanation"],
            search_text=f"{row['search_text']} {row['title']} {row['explanation']}",
            source_ref=row["source_ref"],
            source_version=row["source_version"],
            status=row["status"],
            approved=row["approved"],
            embedding=None,
            embedding_model=None,
            text_hash="test",
        )
        for row in rows
    ]


def _kafka_validator(topic: str) -> jsonschema.Draft202012Validator:
    kafka_schema = json.loads((CONTRACTS_DIR / "kafka.schema.json").read_text(encoding="utf-8"))
    envelope_schema = json.loads(
        (CONTRACTS_DIR / "envelope.schema.json").read_text(encoding="utf-8")
    )
    registry = Registry().with_resources(
        [
            ("envelope.schema.json", Resource.from_contents(envelope_schema)),
            ("kafka.schema.json", Resource.from_contents(kafka_schema)),
        ]
    )
    subschema = {"$ref": f"kafka.schema.json#/$defs/{topic}"}
    return jsonschema.Draft202012Validator(
        subschema,
        registry=registry,
        format_checker=jsonschema.FormatChecker(),
    )


def test_repo_observation_fixtures_match_kafka_schema() -> None:
    validator = _kafka_validator("knowledge.events")
    s7_fixture = json.loads(
        (FIXTURES_DIR / "10-s7-rules-found-pol003.json").read_text(encoding="utf-8")
    )
    empty_fixture = json.loads(
        (FIXTURES_DIR / "11-knowledge-rules-found-empty.json").read_text(encoding="utf-8")
    )
    validator.validate(s7_fixture["upstream_event"])
    validator.validate(empty_fixture["upstream_event"])


def test_kafka_search_rules_pol003_produces_schema_valid_rules_found() -> None:
    cmd_validator = _kafka_validator("knowledge.commands")
    evt_validator = _kafka_validator("knowledge.events")
    command = {
        "event_id": "evt-cmd-1",
        "type": "SearchRules",
        "schema_version": 1,
        "run_id": "run_s7_01",
        "trace_id": "tr_s7_005",
        "causation_id": "step_s7_04",
        "timestamp": "2026-12-01T12:22:58+03:00",
        "payload": {
            "command_id": "cmd_search_rules_pol003",
            "query": "Отказ платежа по правилу POL-003 при нехватке средств",
            "rule_id": "POL-003",
            "rule_version": "v1",
        },
    }
    cmd_validator.validate(command)

    session = _RuleCatalogSession(_seed_rules())
    key, event = process_kafka_message(json.dumps(command).encode("utf-8"), session)  # type: ignore[arg-type]

    evt_validator.validate(event)
    assert key == "run_s7_01"
    assert event["type"] == "RulesFound"
    assert event["schema_version"] == 1
    assert event["causation_id"] == "cmd_search_rules_pol003"
    assert event["payload"]["status"] == "FOUND"
    assert event["payload"]["empty_reason"] is None
    assert len(event["payload"]["rules"]) == 1
    rule = event["payload"]["rules"][0]
    assert rule["rule_id"] == "POL-003"
    assert rule["version"] == "1.0"
    assert set(rule.keys()) == {"rule_id", "version", "title", "excerpt", "source"}


def test_kafka_search_rules_empty_produces_schema_valid_empty_event() -> None:
    cmd_validator = _kafka_validator("knowledge.commands")
    evt_validator = _kafka_validator("knowledge.events")
    command = {
        "event_id": "evt-cmd-2",
        "type": "SearchRules",
        "schema_version": 1,
        "run_id": "run_know_empty_01",
        "trace_id": "tr_know_empty_01",
        "causation_id": None,
        "timestamp": "2026-12-01T12:24:58+03:00",
        "payload": {
            "command_id": "cmd_search_rules_empty_01",
            "query": "Почему нельзя перевести криптовалюту с расчётного счёта ИП?",
        },
    }
    cmd_validator.validate(command)

    session = _RuleCatalogSession(_seed_rules())
    key, event = process_kafka_message(json.dumps(command).encode("utf-8"), session)  # type: ignore[arg-type]

    evt_validator.validate(event)
    assert key == "run_know_empty_01"
    assert event["causation_id"] == "cmd_search_rules_empty_01"
    assert event["payload"] == {
        "command_id": "cmd_search_rules_empty_01",
        "status": "EMPTY",
        "rules": [],
        "empty_reason": "NO_CONFIRMED_SOURCE",
    }


@pytest.mark.parametrize(
    "raw_value",
    [
        None,
        b"\xff\xfe",
        b"not-json",
        json.dumps({"type": "WrongType", "schema_version": 1}).encode("utf-8"),
        json.dumps(
            {
                "event_id": "evt-bad",
                "type": "SearchRules",
                "schema_version": 1,
                "run_id": "run-bad",
                "trace_id": "tr-bad",
                "causation_id": None,
                "timestamp": "2026-12-01T12:00:00Z",
                "payload": {"command_id": "cmd-bad", "query": "   "},
            }
        ).encode("utf-8"),
    ],
)
def test_kafka_invalid_commands_produce_schema_valid_invalid_event(
    raw_value: bytes | None,
) -> None:
    evt_validator = _kafka_validator("knowledge.events")
    session = _RuleCatalogSession(_seed_rules())
    key, event = process_kafka_message(raw_value, session)  # type: ignore[arg-type]

    evt_validator.validate(event)
    assert key == event["run_id"]
    assert event["payload"]["status"] == "EMPTY"
    assert event["payload"]["rules"] == []
    assert event["payload"]["empty_reason"] == "INVALID_SEARCH_COMMAND"
