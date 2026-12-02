from __future__ import annotations

import os
from urllib.parse import quote_plus
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql

from app.store import BankStore, normalize_pg_url


@pytest.fixture
def bank_test_url() -> str:
    return normalize_pg_url(os.environ.get(
        "BANK_TEST_DB_URL", "postgresql://bank:bank_dev@127.0.0.1:5432/bank"
    ))


@pytest.fixture
def bank_store(bank_test_url, monkeypatch):
    monkeypatch.setenv("BANK_ALLOW_FAULT_INJECTION", "true")
    monkeypatch.setenv("BANK_ALLOW_SCENARIO_RESET", "true")
    store = BankStore(
        bank_test_url, schema_name=f"bank_test_{uuid4().hex}", drop_schema_on_close=True
    )
    try:
        yield store
    finally:
        store.close()


@pytest.fixture
def projection_db_url(bank_test_url):
    name = f"projection_test_{uuid4().hex}"
    schema = sql.Identifier(name)
    with psycopg.connect(bank_test_url, autocommit=True) as db:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        separator = "&" if "?" in bank_test_url else "?"
        try:
            yield f"{bank_test_url}{separator}options={quote_plus(f'-csearch_path={name}')}"
        finally:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))
