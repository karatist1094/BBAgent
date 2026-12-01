import asyncio
import json
import logging
import uuid
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
from fastapi import Depends, FastAPI
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from knowledge.config import settings
from knowledge.contracts import SearchRulesRequest, SearchRulesResponse
from knowledge.db import SessionLocal, get_session
from knowledge.search import search_rules


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        fields = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for name in ("trace_id", "command_id", "outcome", "rule_ids", "reason_type"):
            value = getattr(record, name, None)
            if value is not None:
                fields[name] = value
        return json.dumps(fields, ensure_ascii=False)


handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter())
logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
logger = logging.getLogger("knowledge")


def _response(request: SearchRulesRequest, session: Session) -> SearchRulesResponse:
    response = search_rules(session, request)
    logger.info(
        "search_completed",
        extra={
            "trace_id": request.trace_id,
            "command_id": request.command_id,
            "outcome": "found" if response.rules else "empty",
            "rule_ids": [item.rule_id for item in response.rules],
        },
    )
    return response


async def consume_forever() -> None:
    while True:
        consumer = AIOKafkaConsumer(
            settings.kafka_commands_topic,
            bootstrap_servers=settings.kafka_bootstrap_servers,
            group_id=settings.kafka_group_id,
            enable_auto_commit=False,
        )
        producer = AIOKafkaProducer(
            bootstrap_servers=settings.kafka_bootstrap_servers,
            value_serializer=lambda value: json.dumps(value, ensure_ascii=False).encode("utf-8"),
        )
        try:
            await consumer.start()
            await producer.start()
            logger.info("kafka_consumer_started", extra={"outcome": settings.kafka_commands_topic})
            async for message in consumer:
                raw_payload = message.value
                payload = {}
                try:
                    payload = json.loads(raw_payload.decode("utf-8"))
                    request = SearchRulesRequest.model_validate(payload)
                except (UnicodeDecodeError, json.JSONDecodeError, ValidationError) as exc:
                    # Invalid messages are answered and committed; no raw bank/user data is logged.
                    logger.error("command_rejected", extra={"reason_type": type(exc).__name__})
                    response = SearchRulesResponse(
                        command_id=payload.get("command_id") if isinstance(payload, dict) else None,
                        correlation_id=payload.get("correlation_id") if isinstance(payload, dict) else None,
                        run_id=payload.get("run_id") if isinstance(payload, dict) else None,
                        trace_id=payload.get("trace_id") if isinstance(payload, dict) else None,
                        rules=[],
                        reason="INVALID_SEARCH_COMMAND",
                    ).model_dump()
                else:
                    with SessionLocal() as session:
                        response = _response(request, session).model_dump()
                response["event_id"] = str(uuid.uuid4())
                response["occurred_at"] = datetime.now(timezone.utc).isoformat()
                await producer.send_and_wait(settings.kafka_events_topic, response)
                await consumer.commit()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error("kafka_connection_failed", extra={"reason_type": type(exc).__name__})
            await asyncio.sleep(5)
        finally:
            with suppress(Exception):
                await consumer.stop()
            with suppress(Exception):
                await producer.stop()


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = None
    if settings.app_mode in {"kafka", "all"}:
        task = asyncio.create_task(consume_forever())
    yield
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="BBAgent Knowledge Service", version="0.1.0", lifespan=lifespan)


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}


@app.get("/readyz")
def readyz(session: Session = Depends(get_session)) -> dict:
    session.execute(text("SELECT 1"))
    return {"status": "ready", "database": "postgresql"}


@app.post("/api/v1/search-rules", response_model=SearchRulesResponse)
def search_rules_endpoint(request: SearchRulesRequest, session: Session = Depends(get_session)):
    return _response(request, session)
