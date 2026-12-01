import asyncio
import json
import logging
import uuid
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from typing import Annotated, Any

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
from aiokafka.errors import KafkaError
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from knowledge.config import settings
from knowledge.contracts import (
    KafkaRuleItem,
    RulesFoundKafkaEnvelope,
    RulesFoundKafkaPayload,
    SearchRulesKafkaEnvelope,
    SearchRulesRequest,
    SearchRulesResponse,
)
from knowledge.db import SessionLocal, get_session
from knowledge.search import search_rules

SAFE_LOG_FIELDS = (
    "trace_id",
    "run_id",
    "command_id",
    "outcome",
    "rule_ids",
    "reason_type",
    "status_code",
)


class JsonFormatter(logging.Formatter):
    """Structured JSON formatter that emits only explicitly whitelisted safe fields."""

    def format(self, record: logging.LogRecord) -> str:
        fields: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for name in SAFE_LOG_FIELDS:
            value = getattr(record, name, None)
            if value is not None:
                fields[name] = value
        return json.dumps(fields, ensure_ascii=False)


handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter())
logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
logger = logging.getLogger("knowledge")

SessionDep = Annotated[Session, Depends(get_session)]


def _non_empty_str(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _response(request: SearchRulesRequest, session: Session) -> SearchRulesResponse:
    response = search_rules(session, request)
    logger.info(
        "search_completed",
        extra={
            "trace_id": request.trace_id,
            "run_id": request.run_id,
            "command_id": request.command_id,
            "outcome": "found" if response.rules else "empty",
            "rule_ids": [item.rule_id for item in response.rules],
        },
    )
    return response


def _build_rules_found_envelope(
    command: SearchRulesKafkaEnvelope,
    response: SearchRulesResponse,
) -> RulesFoundKafkaEnvelope:
    if response.rules:
        payload = RulesFoundKafkaPayload(
            command_id=command.payload.command_id,
            status="FOUND",
            rules=[
                KafkaRuleItem(
                    rule_id=item.rule_id,
                    version=item.version,
                    title=item.title,
                    excerpt=item.explanation,
                    source=item.source_ref,
                )
                for item in response.rules[:3]
            ],
            empty_reason=None,
        )
    else:
        payload = RulesFoundKafkaPayload(
            command_id=command.payload.command_id,
            status="EMPTY",
            rules=[],
            empty_reason=response.reason or "NO_CONFIRMED_SOURCE",
        )
    return RulesFoundKafkaEnvelope(
        event_id=str(uuid.uuid4()),
        run_id=command.run_id,
        trace_id=command.trace_id,
        causation_id=command.payload.command_id,
        timestamp=datetime.now(UTC).isoformat(),
        payload=payload,
    )


def _build_invalid_command_envelope(raw_message: Any) -> RulesFoundKafkaEnvelope:
    raw_dict = raw_message if isinstance(raw_message, dict) else {}
    raw_payload = raw_dict.get("payload") if isinstance(raw_dict.get("payload"), dict) else {}
    command_id = _non_empty_str(raw_payload.get("command_id")) or _non_empty_str(
        raw_dict.get("command_id")
    )
    run_id = _non_empty_str(raw_dict.get("run_id")) or "unknown"
    trace_id = _non_empty_str(raw_dict.get("trace_id")) or "unknown"
    causation_id = command_id or _non_empty_str(raw_dict.get("event_id"))
    return RulesFoundKafkaEnvelope(
        event_id=str(uuid.uuid4()),
        run_id=run_id,
        trace_id=trace_id,
        causation_id=causation_id,
        timestamp=datetime.now(UTC).isoformat(),
        payload=RulesFoundKafkaPayload(
            command_id=command_id or "unknown",
            status="EMPTY",
            rules=[],
            empty_reason="INVALID_SEARCH_COMMAND",
        ),
    )


def process_kafka_message(raw_value: bytes | None, session: Session) -> tuple[str, dict[str, Any]]:
    """Parse SearchRules envelope, execute rule search, and return (key, RulesFound dict)."""
    parsed: Any = None
    try:
        if raw_value is None:
            raise ValueError("empty kafka message")
        parsed = json.loads(raw_value.decode("utf-8"))
        envelope = SearchRulesKafkaEnvelope.model_validate(parsed)
    except (UnicodeDecodeError, json.JSONDecodeError, ValidationError, ValueError) as exc:
        # Invalid messages are answered with EMPTY and committed; no raw query/user data is logged.
        parsed_dict = parsed if isinstance(parsed, dict) else {}
        parsed_payload = (
            parsed_dict.get("payload") if isinstance(parsed_dict.get("payload"), dict) else {}
        )
        logger.warning(
            "command_rejected",
            extra={
                "reason_type": type(exc).__name__,
                "run_id": _non_empty_str(parsed_dict.get("run_id")),
                "trace_id": _non_empty_str(parsed_dict.get("trace_id")),
                "command_id": _non_empty_str(parsed_payload.get("command_id")),
            },
        )
        event = _build_invalid_command_envelope(parsed)
        return event.run_id, event.model_dump()

    search_req = envelope.to_search_request()
    response = _response(search_req, session)
    event = _build_rules_found_envelope(envelope, response)
    return event.run_id, event.model_dump()


async def consume_forever() -> None:
    """Consume SearchRules commands from Kafka and publish RulesFound events."""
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
                try:
                    with SessionLocal() as session:
                        key, event_payload = process_kafka_message(message.value, session)
                except SQLAlchemyError as exc:
                    logger.error(
                        "kafka_database_error",
                        extra={"reason_type": type(exc).__name__},
                    )
                    raise
                await producer.send_and_wait(
                    settings.kafka_events_topic,
                    value=event_payload,
                    key=key.encode("utf-8"),
                )
                await consumer.commit()
        except asyncio.CancelledError:
            raise
        except (KafkaError, SQLAlchemyError, OSError) as exc:
            logger.error("kafka_loop_retrying", extra={"reason_type": type(exc).__name__})
            await asyncio.sleep(5)
        except Exception as exc:
            logger.error("kafka_unexpected_error", extra={"reason_type": type(exc).__name__})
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


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    _: Request, exc: RequestValidationError
) -> JSONResponse:
    logger.warning(
        "http_validation_error",
        extra={"reason_type": type(exc).__name__, "status_code": 422},
    )
    sanitized_details = [
        {
            "loc": [str(part) for part in err.get("loc", ())],
            "msg": str(err.get("msg", "Invalid value")),
            "type": str(err.get("type", "value_error")),
        }
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={
            "error": "validation_error",
            "message": "Invalid request payload",
            "details": sanitized_details,
        },
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(
    _: Request, exc: StarletteHTTPException
) -> JSONResponse:
    logger.warning(
        "http_error",
        extra={"reason_type": type(exc).__name__, "status_code": exc.status_code},
    )
    detail = exc.detail if isinstance(exc.detail, str) else "Request failed"
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": "http_error", "message": detail},
    )


@app.exception_handler(SQLAlchemyError)
async def sqlalchemy_exception_handler(_: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.error(
        "database_error",
        extra={"reason_type": type(exc).__name__, "status_code": 503},
    )
    return JSONResponse(
        status_code=503,
        content={"error": "database_unavailable", "message": "Database error"},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.error(
        "unhandled_error",
        extra={"reason_type": type(exc).__name__, "status_code": 500},
    )
    return JSONResponse(
        status_code=500,
        content={"error": "internal_error", "message": "Internal server error"},
    )


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}


@app.get("/readyz")
def readyz(session: SessionDep) -> dict:
    session.execute(text("SELECT 1"))
    return {"status": "ready", "database": "postgresql"}


@app.post("/api/v1/search-rules", response_model=SearchRulesResponse)
def search_rules_endpoint(request: SearchRulesRequest, session: SessionDep):
    return _response(request, session)
