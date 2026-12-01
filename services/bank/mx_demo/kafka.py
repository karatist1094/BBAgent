import asyncio
import json
import logging
import sqlite3
from datetime import UTC, datetime

from .domain import utc_text
from .storage import Storage

logger = logging.getLogger(__name__)


def next_event(storage: Storage) -> tuple[str, str, int, str] | None:
    with storage.transaction() as db:
        row = db.execute(
            """SELECT e.payment_id, e.state_version, e.envelope FROM payment_events e
               LEFT JOIN bank_event_deliveries d ON d.payment_id = e.payment_id AND d.state_version = e.state_version
               WHERE d.payment_id IS NULL ORDER BY e.rowid LIMIT 1"""
        ).fetchone()
    if row is None:
        return None
    envelope = row["envelope"]
    return (
        json.loads(envelope)["run_id"],
        row["payment_id"],
        row["state_version"],
        envelope,
    )


def acknowledge(storage: Storage, payment_id: str, version: int) -> None:
    with storage.transaction(write=True) as db:
        db.execute(
            """INSERT OR IGNORE INTO bank_event_deliveries(payment_id, state_version, published_at)
               VALUES (?, ?, ?)""",
            (payment_id, version, utc_text(datetime.now(UTC))),
        )


async def publish_events(storage: Storage, bootstrap: str) -> None:
    from aiokafka import AIOKafkaProducer
    from aiokafka.errors import KafkaError

    while True:
        producer = AIOKafkaProducer(
            bootstrap_servers=bootstrap,
            enable_idempotence=True,
            request_timeout_ms=5_000,
        )
        try:
            await producer.start()
            while True:
                pending = await asyncio.to_thread(next_event, storage)
                if pending is None:
                    await asyncio.sleep(0.25)
                    continue
                run_id, payment_id, version, envelope = pending
                async with asyncio.timeout(10):
                    await producer.send_and_wait(
                        "bank.events",
                        envelope.encode("utf-8"),
                        key=run_id.encode("utf-8"),
                    )
                await asyncio.to_thread(acknowledge, storage, payment_id, version)
        except (KafkaError, OSError, TimeoutError, sqlite3.Error) as error:
            logger.warning("Kafka outbox will retry after %s", type(error).__name__)
        finally:
            await producer.stop()
        await asyncio.sleep(1)
