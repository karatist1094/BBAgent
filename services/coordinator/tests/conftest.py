from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus
from uuid import uuid4

import jsonschema
import psycopg
import pytest
from referencing import Registry, Resource

from coordinator_app.config import Settings
from coordinator_app.db import create_session_factory

CONTRACTS_DIR = Path(__file__).resolve().parents[1] / "contracts"


def _build_schema_registry() -> Registry:
    resources = []
    for schema_file in CONTRACTS_DIR.glob("*.schema.json"):
        data = json.loads(schema_file.read_text(encoding="utf-8"))
        resource = Resource.from_contents(data)
        resources.append((schema_file.name, resource))
        resources.append((schema_file.resolve().as_uri(), resource))
    return Registry().with_resources(resources)


SCHEMA_REGISTRY = _build_schema_registry()


def validate_kafka_topic(topic: str, envelope: dict[str, Any]) -> None:
    kafka_schema = json.loads((CONTRACTS_DIR / "kafka.schema.json").read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(
        {"$ref": f"kafka.schema.json#/$defs/{topic}"},
        registry=SCHEMA_REGISTRY,
    )
    # Attach base schema in registry lookup under kafka.schema.json
    _ = kafka_schema
    validator.validate(envelope)


def validate_agent_request(request_dict: dict[str, Any]) -> None:
    validator = jsonschema.Draft202012Validator(
        {"$ref": "agent.schema.json#/$defs/Request"},
        registry=SCHEMA_REGISTRY,
    )
    validator.validate(request_dict)


DEFAULT_TEST_PG_URL = os.environ.get(
    "COORDINATOR_TEST_DB_URL",
    "postgresql+psycopg://coordinator:coordinator_dev@127.0.0.1:5432/coordinator",
)


def _to_psycopg_dsn(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


@pytest.fixture()
def tmp_db_url() -> str:
    schema = f"coord_test_{uuid4().hex[:12]}"
    admin_dsn = _to_psycopg_dsn(DEFAULT_TEST_PG_URL)
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(f'CREATE SCHEMA "{schema}"')
    sep = "&" if "?" in DEFAULT_TEST_PG_URL else "?"
    test_url = f"{DEFAULT_TEST_PG_URL}{sep}options={quote_plus(f'-csearch_path={schema},public')}"
    try:
        yield test_url
    finally:
        with psycopg.connect(admin_dsn, autocommit=True) as conn:
            conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


@pytest.fixture()
def settings(tmp_db_url: str) -> Settings:
    return Settings(
        db_url=tmp_db_url,
        agent_url="http://agent.local",
        agent_service_token="secret-service-token",
        agent_timeout_seconds=5.0,
        agent_max_retries=2,
        agent_retry_backoff_seconds=0.0,
        max_steps_per_run=8,
    )


@pytest.fixture()
def session_factory(tmp_db_url: str):
    engine, factory = create_session_factory(tmp_db_url)
    try:
        yield factory
    finally:
        engine.dispose()
