import asyncio
import json
import logging
import os
from uuid import NAMESPACE_URL, uuid5

import psycopg

logger = logging.getLogger(__name__)
RUN_STATE = {
    "AWAITING_CONFIRMATION": "WAITING_CONFIRMATION",
    "SIGNED": "PROCESSING",
    "ON_HOLD": "WAITING_DOCUMENTS",
    "ACCEPTED_BY_BANK": "PROCESSING",
    "SENT_TO_BISS": "PROCESSING",
    "SETTLED": "PROCESSING",
    "CREDITED": "COMPLETED",
    "RETURN_PENDING": "PROCESSING",
    "RETURNED": "COMPLETED",
    "REJECTED": "FAILED",
    "CANCELLED": "CANCELLED",
}
OBSERVABLE = (
    "payment_id",
    "document_id",
    "status",
    "display_status",
    "stage",
    "reason_code",
    "reason",
    "next_step",
    "draft_version",
    "state_version",
    "document_date",
    "signed_at",
    "bank_accepted_at",
    "settled_at",
    "credited_at",
    "returned_at",
    "reconciliation",
    "amount",
    "currency",
    "account_balance_after",
)


def status_update(event: dict) -> dict | None:
    if event.get("type") != "BankResult":
        return None
    payload = event.get("payload")
    if (
        not isinstance(payload, dict)
        or payload.get("operation") != "PaymentStatus"
        or "state_version" not in payload
    ):
        return None
    version = payload["state_version"]
    status = payload.get("status")
    if (
        event.get("schema_version") != 1
        or type(version) is not int
        or not 1 <= version <= 9_223_372_036_854_775_807
        or not isinstance(status, str)
        or status not in RUN_STATE
        or not isinstance(payload.get("payment_id"), str)
        or any(
            not isinstance(event.get(key), str) or not event[key]
            for key in ("run_id", "trace_id", "event_id", "timestamp")
        )
    ):
        raise ValueError("Invalid versioned BankResult")
    facts = {name: payload[name] for name in OBSERVABLE if name in payload}
    if any(
        value is not None and type(value) not in {str, int} for value in facts.values()
    ):
        raise ValueError("Invalid BankResult fields")
    update_id = uuid5(NAMESPACE_URL, f"bbagent:run-updated:{event['event_id']}").hex
    return {
        "event_id": update_id,
        "type": "RunUpdated",
        "schema_version": 1,
        "run_id": event["run_id"],
        "trace_id": event["trace_id"],
        "causation_id": event["event_id"],
        "timestamp": event["timestamp"],
        "payload": {
            "version": version,
            "state": RUN_STATE[status],
            "bank_result": facts,
            "payment_status": {
                "id": "obs_" + update_id,
                "kind": "payment_status",
                "source": "bank",
                **facts,
            },
        },
    }


def _normalize_pg_dsn(db_url: str) -> str:
    stripped = db_url.strip()
    if not stripped or stripped.lower().startswith("sqlite"):
        raise ValueError("SQLite is not supported in MX projection; use a PostgreSQL DSN")
    if stripped.startswith("postgresql+psycopg://"):
        return stripped.replace("postgresql+psycopg://", "postgresql://", 1)
    return stripped


class Projection:
    def __init__(self, db_url: str):
        self.db_url = _normalize_pg_dsn(db_url)
        with psycopg.connect(self.db_url) as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS payment_runs(
                       run_id TEXT NOT NULL,
                       payment_id TEXT NOT NULL,
                       version INTEGER NOT NULL,
                       latest_update TEXT NOT NULL,
                       PRIMARY KEY(run_id, payment_id)
                   )"""
            )
            db.execute(
                """CREATE TABLE IF NOT EXISTS updates_outbox(
                       id BIGSERIAL PRIMARY KEY,
                       event_id TEXT UNIQUE NOT NULL,
                       run_id TEXT NOT NULL,
                       envelope TEXT NOT NULL,
                       published INTEGER NOT NULL DEFAULT 0
                   )"""
            )
            db.commit()

    def save(self, event: dict) -> bool:
        update = status_update(event)
        if update is None:
            return False
        run_id = update["run_id"]
        facts = update["payload"]
        payment_id = facts["bank_result"]["payment_id"]
        envelope = json.dumps(
            update, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        )
        with psycopg.connect(self.db_url) as db:
            applied = db.execute(
                """INSERT INTO payment_runs(run_id, payment_id, version, latest_update) VALUES (%s, %s, %s, %s)
                   ON CONFLICT(run_id, payment_id) DO UPDATE SET version = excluded.version,
                   latest_update = excluded.latest_update WHERE excluded.version > payment_runs.version""",
                (run_id, payment_id, facts["version"], envelope),
            )
            if applied.rowcount == 0:
                db.rollback()
                return False
            db.execute(
                """INSERT INTO updates_outbox(event_id, run_id, envelope) VALUES (%s, %s, %s)
                   ON CONFLICT(event_id) DO NOTHING""",
                (update["event_id"], run_id, envelope),
            )
            db.commit()
        return True

    def pending(self) -> list[tuple[str, str, str]]:
        with psycopg.connect(self.db_url) as db:
            return db.execute(
                """SELECT event_id, run_id, envelope FROM updates_outbox WHERE published = 0 ORDER BY id LIMIT 100"""
            ).fetchall()

    def acknowledge(self, event_id: str) -> None:
        with psycopg.connect(self.db_url) as db:
            db.execute(
                "UPDATE updates_outbox SET published = 1 WHERE event_id = %s",
                (event_id,),
            )
            db.commit()


async def run(projection: Projection, bootstrap: str) -> None:
    from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
    from aiokafka.errors import KafkaError

    while True:
        producer = AIOKafkaProducer(
            bootstrap_servers=bootstrap,
            enable_idempotence=True,
            request_timeout_ms=5_000,
        )
        consumer = AIOKafkaConsumer(
            "bank.events",
            bootstrap_servers=bootstrap,
            group_id="bbagent-mx-coordinator",
            enable_auto_commit=False,
            auto_offset_reset="earliest",
            max_partition_fetch_bytes=65_536,
        )
        try:
            await producer.start()
            await consumer.start()
            while True:
                for event_id, run_id, envelope in await asyncio.to_thread(
                    projection.pending
                ):
                    async with asyncio.timeout(10):
                        await producer.send_and_wait(
                            "ui.events",
                            envelope.encode("utf-8"),
                            key=run_id.encode("utf-8"),
                        )
                    await asyncio.to_thread(projection.acknowledge, event_id)
                batches = await consumer.getmany(timeout_ms=500, max_records=100)
                for messages in batches.values():
                    for message in messages:
                        if len(message.value) > 65_536:
                            logger.warning(
                                "Ignored oversized bank event at offset %s",
                                message.offset,
                            )
                            continue
                        try:
                            event = json.loads(message.value)
                            if not isinstance(event, dict):
                                raise TypeError("Bank event is not a JSON object")
                            await asyncio.to_thread(projection.save, event)
                        except (ValueError, TypeError):
                            logger.warning(
                                "Ignored invalid bank event at offset %s",
                                message.offset,
                            )
                if batches:
                    await consumer.commit()
        except (KafkaError, OSError, TimeoutError, psycopg.Error) as error:
            logger.warning("MX coordinator will retry after %s", type(error).__name__)
        finally:
            await consumer.stop()
            await producer.stop()
        await asyncio.sleep(1)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    default_db_url = os.environ.get(
        "MX_COORDINATOR_DB_URL",
        os.environ.get(
            "COORDINATOR_DB_URL",
            "postgresql://coordinator:coordinator_dev@127.0.0.1:5432/coordinator",
        ),
    )
    projection = Projection(default_db_url)
    asyncio.run(
        run(projection, os.environ.get("MX_KAFKA_BOOTSTRAP", "127.0.0.1:19092"))
    )
