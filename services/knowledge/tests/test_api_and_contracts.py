import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from knowledge.app import JsonFormatter, app
from knowledge.config import Settings
from knowledge.db import get_session
from knowledge.models import Rule

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def _load_seed_rules() -> list[Rule]:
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


@dataclass
class _FakeResult:
    rows: list[Any]

    def all(self) -> list[Any]:
        return list(self.rows)


class FakeSession:
    def __init__(self, rules: list[Rule], fail_with: Exception | None = None):
        self.rules = rules
        self.fail_with = fail_with

    def execute(self, *_args: Any, **_kwargs: Any) -> _FakeResult:
        if self.fail_with:
            raise self.fail_with
        return _FakeResult([])

    def scalar(self, stmt: Any) -> Any:
        if self.fail_with:
            raise self.fail_with
        # Exact lookup simulation by inspecting compiled params when available.
        params = stmt.compile().params
        rule_id = next(
            (v for k, v in params.items() if "rule_id" in k),
            None,
        )
        versions = next(
            (v for k, v in params.items() if "version" in k),
            None,
        )
        matches = [r for r in self.rules if r.approved and r.status == "active"]
        if rule_id is not None:
            matches = [r for r in matches if r.rule_id == rule_id]
        if versions is not None:
            version_set = set(versions) if isinstance(versions, (list, tuple)) else {versions}
            matches = [r for r in matches if r.version in version_set]
        matches.sort(key=lambda r: -r.version_seq)
        return matches[0] if matches else None

    def scalars(self, *_args: Any, **_kwargs: Any) -> _FakeResult:
        if self.fail_with:
            raise self.fail_with
        active = [r for r in self.rules if r.approved and r.status == "active"]
        return _FakeResult(active)


@pytest.fixture()
def client_with_rules():
    session = FakeSession(_load_seed_rules())
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    app.dependency_overrides.clear()


def test_healthz_and_readyz_ok(client_with_rules: TestClient) -> None:
    health = client_with_rules.get("/healthz")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    ready = client_with_rules.get("/readyz")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready", "database": "postgresql"}


def test_readyz_returns_503_on_db_error_without_leaking_dsn() -> None:
    secret_exc = OperationalError(
        "SELECT 1",
        {},
        Exception("connection to postgresql://user:supersecret@db:5432/bbagent failed"),
    )
    app.dependency_overrides[get_session] = lambda: FakeSession([], fail_with=secret_exc)
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.get("/readyz")
    app.dependency_overrides.clear()

    assert resp.status_code == 503
    assert resp.json() == {"error": "database_unavailable", "message": "Database error"}
    assert "supersecret" not in resp.text


def test_search_rules_exact_id_and_version_alias(client_with_rules: TestClient) -> None:
    resp = client_with_rules.post(
        "/api/v1/search-rules",
        json={
            "command_id": "cmd-42",
            "run_id": "run-42",
            "trace_id": "trace-42",
            "query": "",
            "rule_id": "pol-003",
            "rule_version": "v1",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["event_type"] == "RulesFound"
    assert body["reason"] is None
    assert len(body["rules"]) == 1
    assert body["rules"][0]["rule_id"] == "POL-003"
    assert body["rules"][0]["version"] == "1.0"
    assert body["rules"][0]["relevance"] == 1.0


def test_search_rules_unknown_version_and_unknown_id(client_with_rules: TestClient) -> None:
    resp_ver = client_with_rules.post(
        "/api/v1/search-rules",
        json={"query": "", "rule_id": "POL-003", "version": "v99"},
    )
    assert resp_ver.status_code == 200
    assert resp_ver.json()["rules"] == []
    assert resp_ver.json()["reason"] == "RULE_VERSION_NOT_FOUND"

    resp_id = client_with_rules.post(
        "/api/v1/search-rules",
        json={"query": "", "rule_id": "POL-999"},
    )
    assert resp_id.status_code == 200
    assert resp_id.json()["rules"] == []
    assert resp_id.json()["reason"] == "RULE_NOT_FOUND"


def test_search_rules_lexical_hit_and_empty(client_with_rules: TestClient) -> None:
    hit = client_with_rules.post(
        "/api/v1/search-rules",
        json={"query": "Почему не хватило денег на оплату?", "limit": 3},
    )
    assert hit.status_code == 200
    assert hit.json()["rules"][0]["rule_id"] == "POL-003"
    assert hit.json()["reason"] is None

    empty = client_with_rules.post(
        "/api/v1/search-rules",
        json={"query": "Можно ли перевести криптовалюту с расчётного счёта?"},
    )
    assert empty.status_code == 200
    assert empty.json()["rules"] == []
    assert empty.json()["reason"] == "NO_CONFIRMED_SOURCE"


def test_validation_error_does_not_echo_sensitive_input(
    client_with_rules: TestClient,
) -> None:
    resp = client_with_rules.post(
        "/api/v1/search-rules",
        json={"query": "", "rule_id": "   ", "limit": 10},
    )
    assert resp.status_code == 422
    data = resp.json()
    assert data["error"] == "validation_error"
    assert "details" in data
    for detail in data["details"]:
        assert "input" not in detail


def test_unhandled_error_returns_500_without_traceback() -> None:
    app.dependency_overrides[get_session] = lambda: FakeSession(
        [], fail_with=RuntimeError("internal secret path /var/secret")
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.post("/api/v1/search-rules", json={"query": "недостаточно средств"})
    app.dependency_overrides.clear()

    assert resp.status_code == 500
    assert resp.json() == {"error": "internal_error", "message": "Internal server error"}
    assert "secret" not in resp.text


def test_json_formatter_strips_non_whitelisted_fields(
    client_with_rules: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    formatter = JsonFormatter()
    record = SimpleNamespace(
        levelname="INFO",
        name="knowledge",
        getMessage=lambda: "search_completed",
        trace_id="tr-1",
        command_id="cmd-1",
        outcome="found",
        rule_ids=["POL-003"],
        query="SENSITIVE_QUERY_TEXT",
        unp="791006979",
        account_number="BY02BPSB30121962750139330010",
    )
    formatted = formatter.format(record)  # type: ignore[arg-type]
    assert "SENSITIVE_QUERY_TEXT" not in formatted
    assert "791006979" not in formatted
    assert "BY02BPSB30121962750139330010" not in formatted
    assert "POL-003" in formatted

    with caplog.at_level("INFO", logger="knowledge"):
        client_with_rules.post(
            "/api/v1/search-rules",
            json={
                "command_id": "cmd-log-1",
                "trace_id": "tr-log-1",
                "query": "СЕКРЕТНЫЙ_ЗАПРОС_ПОЛЬЗОВАТЕЛЯ недостаточно средств",
            },
        )
    joined = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "СЕКРЕТНЫЙ_ЗАПРОС_ПОЛЬЗОВАТЕЛЯ" not in joined


def test_settings_sqlalchemy_url_normalization() -> None:
    assert (
        Settings(database_url="postgres://u:p@h:5432/db").sqlalchemy_url()
        == "postgresql+psycopg://u:p@h:5432/db"
    )
    assert (
        Settings(database_url="postgresql://u:p@h:5432/db").sqlalchemy_url()
        == "postgresql+psycopg://u:p@h:5432/db"
    )
    with pytest.raises(ValueError):
        Settings(database_url="sqlite:///local.db").sqlalchemy_url()
