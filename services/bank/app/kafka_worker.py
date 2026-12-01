from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
from contextlib import suppress

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
from aiokafka.errors import KafkaError

from app.kafka_commands import KafkaCommandProcessor
from app.store import BankStore

logger = logging.getLogger("mock_bank.kafka")


async def run_kafka_worker(
    store: BankStore,
    bootstrap: str,
    *,
    commands_topic: str | None = None,
    events_topic: str | None = None,
    group_id: str | None = None,
) -> None:
    cmd_topic = commands_topic or os.getenv("BANK_KAFKA_COMMANDS_TOPIC", "bank.commands")
    evt_topic = events_topic or os.getenv("BANK_KAFKA_EVENTS_TOPIC", "bank.events")
    consumer_group = group_id or os.getenv("BANK_KAFKA_GROUP_ID", "bbagent-mock-bank")
    processor = KafkaCommandProcessor(store)

    while True:
        producer = AIOKafkaProducer(
            bootstrap_servers=bootstrap,
            enable_idempotence=True,
            request_timeout_ms=5_000,
        )
        consumer = AIOKafkaConsumer(
            cmd_topic,
            bootstrap_servers=bootstrap,
            group_id=consumer_group,
            enable_auto_commit=False,
            auto_offset_reset="earliest",
            max_partition_fetch_bytes=131_072,
        )
        try:
            await producer.start()
            await consumer.start()
            logger.info("mock-bank Kafka worker started on %s", bootstrap)
            while True:
                await _flush_outbox(store, producer, evt_topic)
                batches = await consumer.getmany(timeout_ms=250, max_records=50)
                for messages in batches.values():
                    for message in messages:
                        await _handle_command_message(processor, message.value)
                if batches:
                    await _flush_outbox(store, producer, evt_topic)
                    await consumer.commit()
        except asyncio.CancelledError:
            raise
        except (KafkaError, OSError, TimeoutError, sqlite3.Error) as exc:
            logger.warning("mock-bank Kafka worker retrying after %s", type(exc).__name__)
            await asyncio.sleep(2)
        finally:
            with suppress(Exception):
                await consumer.stop()
            with suppress(Exception):
                await producer.stop()


async def _flush_outbox(
    store: BankStore, producer: AIOKafkaProducer, default_topic: str
) -> None:
    while True:
        pending = await asyncio.to_thread(store.next_outbox_events, limit=50)
        if not pending:
            return
        for item in pending:
            topic = item["topic"] or default_topic
            run_id = str(item["run_id"])
            payload = str(item["envelope"]).encode("utf-8")
            async with asyncio.timeout(10):
                await producer.send_and_wait(
                    topic,
                    payload,
                    key=run_id.encode("utf-8"),
                )
            await asyncio.to_thread(store.acknowledge_outbox_event, item["event_id"])


async def _handle_command_message(processor: KafkaCommandProcessor, raw_value: bytes) -> None:
    if len(raw_value) > 131_072:
        logger.warning("Ignored oversized Kafka command")
        return
    try:
        envelope = json.loads(raw_value.decode("utf-8"))
        if not isinstance(envelope, dict):
            raise TypeError("Command must be a JSON object")
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
        logger.warning("Ignored invalid Kafka command: %s", type(exc).__name__)
        return
    await asyncio.to_thread(processor.process_envelope, envelope)
