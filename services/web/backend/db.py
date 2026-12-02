from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

PG_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  actor TEXT,
  client TEXT,
  can_sign INTEGER,
  csrf TEXT,
  balance TEXT DEFAULT '3000.00',
  owner_id TEXT,
  access_token TEXT,
  expires_at DOUBLE PRECISION
);
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS owner_id TEXT;
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS access_token TEXT;
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS expires_at DOUBLE PRECISION;

CREATE TABLE IF NOT EXISTS runs (
  seq BIGSERIAL,
  id TEXT PRIMARY KEY,
  owner TEXT,
  request_key TEXT,
  version INTEGER,
  trace TEXT,
  data TEXT,
  UNIQUE(owner, request_key)
);

CREATE TABLE IF NOT EXISTS challenges (
  payment TEXT PRIMARY KEY,
  actor TEXT,
  version INTEGER,
  token TEXT,
  expires DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS decisions (
  payment TEXT,
  version INTEGER,
  outcome TEXT,
  PRIMARY KEY(payment, version)
);

CREATE TABLE IF NOT EXISTS outbox (
  seq BIGSERIAL,
  id TEXT PRIMARY KEY,
  body TEXT
);
"""


def normalize_pg_dsn(raw: str) -> str:
    value = raw.strip()
    if value.lower().startswith("sqlite"):
        raise RuntimeError("SQLite is not supported in production; BBAGENT_DB_URL must be a PostgreSQL DSN.")
    if value.startswith("postgres://"):
        return "postgresql://" + value[len("postgres://"):]
    return value


class PostgresWebStore:
    """PostgreSQL-backed store using psycopg_pool.ConnectionPool with dict_row."""

    def __init__(self, dsn: str):
        self.dsn = normalize_pg_dsn(dsn)
        self.pool = ConnectionPool(
            conninfo=self.dsn,
            min_size=1,
            max_size=10,
            kwargs={"row_factory": dict_row},
            open=False,
        )
        self._schema_ready = False
        self._lock = threading.Lock()

    def open(self) -> None:
        self.pool.open()
        self.ensure_schema()

    def close(self) -> None:
        self.pool.close()

    def ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._lock:
            if self._schema_ready:
                return
            with self.pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(PG_SCHEMA_SQL)
                conn.commit()
            self._schema_ready = True

    @contextmanager
    def _conn(self):
        self.ensure_schema()
        with self.pool.connection() as conn:
            yield conn

    def ping(self) -> None:
        with self._conn() as conn:
            conn.execute("SELECT 1").fetchone()

    def get_session(self, sid: str | None) -> dict[str, Any] | None:
        if not sid:
            return None
        with self._conn() as conn:
            return conn.execute("SELECT * FROM sessions WHERE id=%s", (sid,)).fetchone()

    def create_session(
        self,
        sid: str,
        actor: str,
        client: str,
        can_sign: int,
        csrf: str,
        owner_id: str,
        access_token: str | None,
        expires_at: float,
        balance: str = "3000.00",
    ) -> dict[str, Any]:
        with self._conn() as conn:
            row = conn.execute(
                """
                INSERT INTO sessions(id, actor, client, can_sign, csrf, balance, owner_id, access_token, expires_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING *
                """,
                (sid, actor, client, can_sign, csrf, balance, owner_id, access_token, expires_at),
            ).fetchone()
            conn.commit()
            assert row is not None
            return row

    def delete_session(self, sid: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM sessions WHERE id=%s", (sid,))
            conn.commit()

    def update_session_balance(self, sid: str, balance: str) -> None:
        with self._conn() as conn:
            conn.execute("UPDATE sessions SET balance=%s WHERE id=%s", (balance, sid))
            conn.commit()

    def set_session_can_sign(self, sid: str, can_sign: int) -> None:
        with self._conn() as conn:
            conn.execute("UPDATE sessions SET can_sign=%s WHERE id=%s", (can_sign, sid))
            conn.commit()

    def expire_session(self, sid: str, expires_at: float) -> None:
        with self._conn() as conn:
            conn.execute("UPDATE sessions SET expires_at=%s WHERE id=%s", (expires_at, sid))
            conn.commit()

    def get_run_by_key(self, owner: str, request_key: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            return conn.execute(
                "SELECT id FROM runs WHERE owner=%s AND request_key=%s",
                (owner, request_key),
            ).fetchone()

    def get_owned_run(self, owner: str, run_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            return conn.execute(
                "SELECT * FROM runs WHERE id=%s AND owner=%s",
                (run_id, owner),
            ).fetchone()

    def get_run_by_trace(self, run_id: str, trace_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            return conn.execute(
                "SELECT * FROM runs WHERE id=%s AND trace=%s",
                (run_id, trace_id),
            ).fetchone()

    def list_runs(self, owner: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM runs WHERE owner=%s ORDER BY seq DESC LIMIT %s",
                (owner, limit),
            ).fetchall()
            return list(reversed(rows))

    def insert_run(self, run_id: str, owner: str, request_key: str, version: int, trace: str, data: dict) -> dict[str, Any]:
        payload = json.dumps(data)
        with self._conn() as conn:
            row = conn.execute(
                """
                INSERT INTO runs(id, owner, request_key, version, trace, data)
                VALUES (%s,%s,%s,%s,%s,%s)
                RETURNING *
                """,
                (run_id, owner, request_key, version, trace, payload),
            ).fetchone()
            conn.commit()
            assert row is not None
            return row

    def update_run(self, run_id: str, data: dict) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE runs SET version=version+1, data=%s WHERE id=%s",
                (json.dumps(data), run_id),
            )
            conn.commit()

    def set_run_snapshot(self, run_id: str, version: int, data: dict) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE runs SET version=%s, data=%s WHERE id=%s",
                (version, json.dumps(data), run_id),
            )
            conn.commit()

    def find_payment(self, owner: str, payment_id: str) -> tuple[dict[str, Any], dict, dict] | None:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM runs WHERE owner=%s ORDER BY seq DESC",
                (owner,),
            ).fetchall()
        for row in rows:
            data = json.loads(row["data"])
            payment = data.get("payment")
            if payment and payment.get("id") == payment_id:
                return row, data, payment
        return None

    def get_challenge(self, payment_id: str, actor_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            return conn.execute(
                "SELECT * FROM challenges WHERE payment=%s AND actor=%s",
                (payment_id, actor_id),
            ).fetchone()

    def upsert_challenge(self, payment_id: str, actor_id: str, version: int, token: str, expires: float) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO challenges(payment, actor, version, token, expires)
                VALUES (%s,%s,%s,%s,%s)
                ON CONFLICT (payment) DO UPDATE SET
                  actor=EXCLUDED.actor,
                  version=EXCLUDED.version,
                  token=EXCLUDED.token,
                  expires=EXCLUDED.expires
                """,
                (payment_id, actor_id, version, token, expires),
            )
            conn.commit()

    def delete_challenges(self, payment_id: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM challenges WHERE payment=%s", (payment_id,))
            conn.commit()

    def get_decision(self, payment_id: str, version: int) -> dict[str, Any] | None:
        with self._conn() as conn:
            return conn.execute(
                "SELECT outcome FROM decisions WHERE payment=%s AND version=%s",
                (payment_id, version),
            ).fetchone()

    def upsert_decision(self, payment_id: str, version: int, outcome: dict) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO decisions(payment, version, outcome)
                VALUES (%s,%s,%s)
                ON CONFLICT (payment, version) DO UPDATE SET outcome=EXCLUDED.outcome
                """,
                (payment_id, version, json.dumps(outcome)),
            )
            conn.commit()

    def delete_decision(self, payment_id: str, version: int) -> None:
        with self._conn() as conn:
            conn.execute(
                "DELETE FROM decisions WHERE payment=%s AND version=%s",
                (payment_id, version),
            )
            conn.commit()

    def insert_outbox(self, event_id: str, body: str) -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO outbox(id, body) VALUES (%s,%s) ON CONFLICT (id) DO NOTHING",
                (event_id, body),
            )
            conn.commit()

    def list_outbox(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._conn() as conn:
            return conn.execute(
                "SELECT * FROM outbox ORDER BY seq LIMIT %s",
                (limit,),
            ).fetchall()

    def delete_outbox(self, event_id: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM outbox WHERE id=%s", (event_id,))
            conn.commit()


class MemoryWebStore:
    """Thread-safe in-memory store for demo mode and unit tests (zero sqlite3)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._sessions: dict[str, dict[str, Any]] = {}
        self._runs: dict[str, dict[str, Any]] = {}
        self._run_order: list[str] = []
        self._challenges: dict[str, dict[str, Any]] = {}
        self._decisions: dict[tuple[str, int], str] = {}
        self._outbox: list[dict[str, Any]] = []

    def open(self) -> None:
        return None

    def close(self) -> None:
        return None

    def ping(self) -> None:
        return None

    def get_session(self, sid: str | None) -> dict[str, Any] | None:
        if not sid:
            return None
        with self._lock:
            row = self._sessions.get(sid)
            return dict(row) if row is not None else None

    def create_session(
        self,
        sid: str,
        actor: str,
        client: str,
        can_sign: int,
        csrf: str,
        owner_id: str,
        access_token: str | None,
        expires_at: float,
        balance: str = "3000.00",
    ) -> dict[str, Any]:
        row = {
            "id": sid,
            "actor": actor,
            "client": client,
            "can_sign": can_sign,
            "csrf": csrf,
            "balance": balance,
            "owner_id": owner_id,
            "access_token": access_token,
            "expires_at": expires_at,
        }
        with self._lock:
            self._sessions[sid] = row
        return dict(row)

    def delete_session(self, sid: str) -> None:
        with self._lock:
            self._sessions.pop(sid, None)

    def update_session_balance(self, sid: str, balance: str) -> None:
        with self._lock:
            if sid in self._sessions:
                self._sessions[sid]["balance"] = balance

    def set_session_can_sign(self, sid: str, can_sign: int) -> None:
        with self._lock:
            if sid in self._sessions:
                self._sessions[sid]["can_sign"] = can_sign

    def set_session_actor_client(self, sid: str, actor: str, client: str, can_sign: int) -> None:
        with self._lock:
            if sid in self._sessions:
                self._sessions[sid]["actor"] = actor
                self._sessions[sid]["client"] = client
                self._sessions[sid]["can_sign"] = can_sign

    def expire_session(self, sid: str, expires_at: float) -> None:
        with self._lock:
            if sid in self._sessions:
                self._sessions[sid]["expires_at"] = expires_at

    def get_run_by_key(self, owner: str, request_key: str) -> dict[str, Any] | None:
        with self._lock:
            for row in self._runs.values():
                if row["owner"] == owner and row["request_key"] == request_key:
                    return {"id": row["id"]}
            return None

    def get_owned_run(self, owner: str, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._runs.get(run_id)
            if row and row["owner"] == owner:
                return dict(row)
            return None

    def get_run_by_trace(self, run_id: str, trace_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._runs.get(run_id)
            if row and row["trace"] == trace_id:
                return dict(row)
            return None

    def list_runs(self, owner: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            matched = [dict(self._runs[rid]) for rid in self._run_order if self._runs[rid]["owner"] == owner]
            return matched[-limit:]

    def insert_run(self, run_id: str, owner: str, request_key: str, version: int, trace: str, data: dict) -> dict[str, Any]:
        row = {
            "id": run_id,
            "owner": owner,
            "request_key": request_key,
            "version": version,
            "trace": trace,
            "data": json.dumps(data),
        }
        with self._lock:
            self._runs[run_id] = row
            self._run_order.append(run_id)
        return dict(row)

    def update_run(self, run_id: str, data: dict) -> None:
        with self._lock:
            if run_id in self._runs:
                self._runs[run_id]["version"] += 1
                self._runs[run_id]["data"] = json.dumps(data)

    def set_run_snapshot(self, run_id: str, version: int, data: dict) -> None:
        with self._lock:
            if run_id in self._runs:
                self._runs[run_id]["version"] = version
                self._runs[run_id]["data"] = json.dumps(data)

    def find_payment(self, owner: str, payment_id: str) -> tuple[dict[str, Any], dict, dict] | None:
        with self._lock:
            for rid in reversed(self._run_order):
                row = self._runs[rid]
                if row["owner"] != owner:
                    continue
                data = json.loads(row["data"])
                payment = data.get("payment")
                if payment and payment.get("id") == payment_id:
                    return dict(row), data, payment
            return None

    def get_challenge(self, payment_id: str, actor_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._challenges.get(payment_id)
            if row and row["actor"] == actor_id:
                return dict(row)
            return None

    def upsert_challenge(self, payment_id: str, actor_id: str, version: int, token: str, expires: float) -> None:
        with self._lock:
            self._challenges[payment_id] = {
                "payment": payment_id,
                "actor": actor_id,
                "version": version,
                "token": token,
                "expires": expires,
            }

    def delete_challenges(self, payment_id: str) -> None:
        with self._lock:
            self._challenges.pop(payment_id, None)

    def get_decision(self, payment_id: str, version: int) -> dict[str, Any] | None:
        with self._lock:
            outcome = self._decisions.get((payment_id, version))
            return {"outcome": outcome} if outcome is not None else None

    def upsert_decision(self, payment_id: str, version: int, outcome: dict) -> None:
        with self._lock:
            self._decisions[(payment_id, version)] = json.dumps(outcome)

    def delete_decision(self, payment_id: str, version: int) -> None:
        with self._lock:
            self._decisions.pop((payment_id, version), None)

    def insert_outbox(self, event_id: str, body: str) -> None:
        with self._lock:
            if not any(item["id"] == event_id for item in self._outbox):
                self._outbox.append({"id": event_id, "body": body})

    def list_outbox(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(item) for item in self._outbox[:limit]]

    def delete_outbox(self, event_id: str) -> None:
        with self._lock:
            self._outbox = [item for item in self._outbox if item["id"] != event_id]
