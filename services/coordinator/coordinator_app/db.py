from __future__ import annotations

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings
from .models import Base


def normalize_db_url(db_url: str) -> str:
    stripped = db_url.strip()
    if not stripped or stripped.lower().startswith("sqlite"):
        raise ValueError("SQLite is not supported; configure a PostgreSQL DSN")
    if stripped.startswith("postgresql://"):
        return stripped.replace("postgresql://", "postgresql+psycopg://", 1)
    if stripped.startswith("postgres://"):
        return stripped.replace("postgres://", "postgresql+psycopg://", 1)
    if not stripped.startswith("postgresql+psycopg://"):
        raise ValueError("db_url must use postgresql+psycopg:// (or postgresql://)")
    return stripped


def build_engine(db_url: str) -> Engine:
    normalized = normalize_db_url(db_url)
    return create_engine(
        normalized,
        pool_pre_ping=True,
        future=True,
    )


def init_db(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.exec_driver_sql("SELECT pg_advisory_xact_lock(73910422)")
        Base.metadata.create_all(conn)
        conn.exec_driver_sql("""
            CREATE OR REPLACE FUNCTION prevent_audit_mutation() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'Coordinator audit is append-only';
            END;
            $$;
            CREATE OR REPLACE TRIGGER coordinator_audit_append_only
            BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_events
            FOR EACH STATEMENT EXECUTE FUNCTION prevent_audit_mutation();
        """)


def create_session_factory(db_url: str | None = None) -> tuple[Engine, sessionmaker[Session]]:
    url = db_url or get_settings().db_url
    engine = build_engine(url)
    init_db(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return engine, factory
