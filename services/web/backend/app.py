import asyncio
import base64
import binascii
import json
import logging
import os
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from .demo import run_demo

logger = logging.getLogger("bbagent.web")

BROKERS = os.getenv("BBAGENT_KAFKA", "").strip()
BANK_URL = os.getenv("BBAGENT_BANK_URL", "").strip().rstrip("/")
PROFILE_URL = os.getenv("BBAGENT_PROFILE_URL", "").strip().rstrip("/")
COOKIE = "bbagent_bank" if BROKERS else "bbagent"
DB_PATH = os.getenv("BBAGENT_DB", "web-bank.sqlite3" if BROKERS else "web.sqlite3")
if DB_PATH != ":memory:" and not DB_PATH.startswith("file:"):
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)

DB = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=10.0)
DB.row_factory = sqlite3.Row
if DB_PATH != ":memory:":
    DB.execute("PRAGMA journal_mode=WAL")
DB.execute("PRAGMA busy_timeout=5000")
DB.executescript("""
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, actor TEXT, client TEXT, can_sign INTEGER, csrf TEXT,
  balance TEXT DEFAULT '3000.00', owner_id TEXT, access_token TEXT
);
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, owner TEXT, request_key TEXT, version INTEGER, trace TEXT, data TEXT,
  UNIQUE(owner, request_key)
);
CREATE TABLE IF NOT EXISTS challenges (
  payment TEXT PRIMARY KEY, actor TEXT, version INTEGER, token TEXT, expires REAL
);
CREATE TABLE IF NOT EXISTS decisions (
  payment TEXT, version INTEGER, outcome TEXT, PRIMARY KEY(payment, version)
);
CREATE TABLE IF NOT EXISTS outbox (id TEXT PRIMARY KEY, body TEXT);
""")
_SESSION_COLS = {row["name"] for row in DB.execute("PRAGMA table_info(sessions)").fetchall()}
if "owner_id" not in _SESSION_COLS:
    DB.execute("ALTER TABLE sessions ADD COLUMN owner_id TEXT")
if "access_token" not in _SESSION_COLS:
    DB.execute("ALTER TABLE sessions ADD COLUMN access_token TEXT")
DB.commit()

STATE_TO_STATUS = {
    "RUNNING": "working",
    "PROCESSING": "submitting",
    "WAITING_CONFIRMATION": "waiting_confirmation",
    "WAITING_CLARIFICATION": "clarify",
    "WAITING_DOCUMENTS": "submitting",
    "COMPLETED": "complete",
    "CANCELLED": "cancelled",
    "FAILED": "failed",
}
FINAL_BANK_STATUSES = frozenset({
    "CREDITED", "RETURNED", "REJECTED", "CANCELLED", "EXECUTED",
    "Исполнен", "Зачислен", "Возвращён", "Отклонён", "Отменён",
})
REJECTED_BANK_STATUSES = frozenset({"REJECTED", "Отклонён"})
SIGNER_ROLES = frozenset({"CLIENT_ACCOUNTANT", "CLIENT_ADMIN"})
DEFAULT_ANSWERS = {
    "working": "Обрабатываем запрос…",
    "submitting": "Ожидаем ответ банка…",
    "waiting_confirmation": "Черновик готов. Проверьте реквизиты и подтвердите отправку.",
    "clarify": "Уточните детали запроса.",
    "complete": "Запрос выполнен.",
    "cancelled": "Черновик отменён. Платёж не отправлен.",
    "failed": "Не удалось выполнить операцию.",
}


def now():
    return datetime.now(timezone.utc).isoformat()


def _valid_uuid(value: str | None) -> str:
    if value:
        try:
            return str(UUID(value))
        except ValueError:
            pass
    return str(uuid4())


def _extract_bearer(header_value: str | None) -> str | None:
    if not header_value:
        return None
    scheme, sep, token = header_value.partition(" ")
    if sep and scheme.lower() == "bearer" and token.strip():
        return token.strip()
    return None


def _jwt_claims(token: str) -> dict:
    """Decode JWT payload without verifying signature (only call after profile-service validates token)."""
    parts = token.split(".")
    if len(parts) != 3:
        return {}
    payload = parts[1] + "=" * (-len(parts[1]) % 4)
    try:
        decoded = base64.urlsafe_b64decode(payload.encode("ascii"))
        data = json.loads(decoded.decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return {}


def _cookie_secure(request: Request) -> bool:
    explicit = os.getenv("BBAGENT_COOKIE_SECURE", "").strip().lower()
    if explicit:
        return explicit in ("1", "true", "yes")
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return request.url.scheme == "https" or forwarded_proto == "https"


def _extract_bank_error(response: httpx.Response, fallback: str) -> str:
    try:
        payload = response.json()
    except ValueError:
        return fallback
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict) and isinstance(error.get("message"), str) and error["message"].strip():
            return error["message"].strip()
        if isinstance(payload.get("detail"), str) and payload["detail"].strip():
            return payload["detail"].strip()
    return fallback


def session(request: Request):
    row = DB.execute("SELECT * FROM sessions WHERE id=?", (request.cookies.get(COOKIE),)).fetchone()
    if not row:
        raise HTTPException(401, "Откройте банковскую сессию.")
    return row


def verify(request: Request):
    row = session(request)
    if not secrets.compare_digest(row["csrf"], request.headers.get("x-csrf-token", "")):
        raise HTTPException(403, "Обновите страницу для подтверждения сессии.")
    return row


def envelope(kind, row, payload):
    return dict(event_id=str(uuid4()), type=kind, schema_version=1, run_id=row["id"],
                trace_id=row["trace"], causation_id=payload.get("decision_id") or row["request_key"],
                timestamp=now(), payload=payload)


def emit(kind, row, payload):
    event = envelope(kind, row, payload)
    DB.execute("INSERT INTO outbox VALUES (?,?)", (event["event_id"], json.dumps(event)))


def owned(owner, run_id):
    row = DB.execute("SELECT * FROM runs WHERE id=? AND owner=?", (run_id, owner)).fetchone()
    if row is None:
        raise HTTPException(404, "Запрос не найден в этой сессии.")
    return row


def snapshot(row):
    return json.loads(row["data"]) | dict(run_id=row["id"], version=row["version"], trace_id=row["trace"])


def replace(row, data):
    DB.execute("UPDATE runs SET version=version+1, data=? WHERE id=?", (json.dumps(data), row["id"]))


def find_payment(owner, payment_id):
    rows = DB.execute("SELECT * FROM runs WHERE owner=? ORDER BY rowid DESC", (owner,))
    for row in rows:
        data = json.loads(row["data"])
        payment = data.get("payment")
        if payment and payment["id"] == payment_id:
            return row, data, payment
    raise HTTPException(404, "Платёж не найден в этой сессии.")


def normalize_run_updated(current: dict, data: dict) -> dict:
    """Normalize coordinator/MX RunUpdated payload (kafka.schema.json) into the web UI snapshot."""
    version = int(data["version"])
    state = data.get("state")
    if isinstance(state, str) and state in STATE_TO_STATUS:
        status = STATE_TO_STATUS[state]
    elif isinstance(data.get("status"), str) and data["status"].strip():
        status = data["status"].strip()
    else:
        status = current.get("status", "working")

    bank_result_raw = data.get("bank_result")
    payment_status_raw = data.get("payment_status")
    bank_info: dict = {}
    if isinstance(bank_result_raw, dict):
        bank_info.update(bank_result_raw)
    if isinstance(payment_status_raw, dict):
        bank_info.update(payment_status_raw)

    payment = current.get("payment")
    if isinstance(data.get("card"), dict):
        card = data["card"]
        doc_id_raw = card.get("document_id") or bank_info.get("document_id")
        payment = {
            "id": str(card["payment_id"]),
            "version": int(card["draft_version"]),
            "recipient": str(card["recipient"]),
            "account": str(card["account_id"]),
            "purpose": str(card["purpose"]),
            "amount": str(card["amount"]),
            "fee": str(card.get("fee", "0.00")),
            "total": str(card.get("total", card["amount"])),
            "currency": str(card.get("currency", "BYN")),
        }
        if doc_id_raw is not None:
            payment["document_id"] = str(doc_id_raw)
    elif isinstance(data.get("payment"), dict):
        payment = data["payment"]

    bank_status = (
        data.get("bank_status")
        or bank_info.get("display_status")
        or bank_info.get("status")
        or current.get("bank_status")
    )
    signed_at = data.get("signed_at") or bank_info.get("signed_at") or current.get("signed_at")
    confirmed_at = data.get("confirmed_at") or current.get("confirmed_at")

    balance = (
        data.get("balance")
        or bank_info.get("account_balance_after")
        or bank_info.get("available")
    )
    if balance is None and bank_info.get("operation") == "Balance":
        balance = bank_info.get("balance")
        if balance is None and isinstance(bank_info.get("accounts"), list) and bank_info["accounts"]:
            first_account = bank_info["accounts"][0]
            if isinstance(first_account, dict):
                balance = first_account.get("available") or first_account.get("balance")
    if balance is None:
        balance = current.get("balance")

    rejection_text = None
    reasons = bank_info.get("rejection_reasons")
    if isinstance(reasons, list):
        parts = [str(item["reason"]).strip() for item in reasons if isinstance(item, dict) and item.get("reason")]
        if parts:
            rejection_text = "; ".join(parts)

    answer = (
        data.get("answer")
        or data.get("message")
        or data.get("rejection")
        or rejection_text
        or bank_info.get("next_step")
        or bank_info.get("reason")
        or (bank_status if isinstance(bank_status, str) and bank_info else None)
        or current.get("answer")
        or DEFAULT_ANSWERS.get(status, "Обрабатываем запрос…")
    )

    updated = {
        "message": current.get("message"),
        "status": status,
        "answer": answer,
        "upstream_version": version,
    }
    if payment is not None:
        updated["payment"] = payment
    if bank_status is not None:
        updated["bank_status"] = str(bank_status)
    if signed_at is not None:
        updated["signed_at"] = signed_at
    if confirmed_at is not None:
        updated["confirmed_at"] = confirmed_at
    if balance is not None:
        updated["balance"] = str(balance)

    merged_bank_result = bank_info or current.get("bank_result")
    if merged_bank_result:
        updated["bank_result"] = merged_bank_result

    for field in ("sources", "trace", "forecast"):
        value = data.get(field) if field in data else current.get(field)
        if value is not None:
            updated[field] = value

    if "choices" in data:
        updated["choices"] = data["choices"]
    elif status == "clarify" and current.get("choices"):
        updated["choices"] = current["choices"]

    return updated


async def bridge():
    from aiokafka import AIOKafkaConsumer, AIOKafkaProducer

    bootstrap = [item.strip() for item in BROKERS.split(",") if item.strip()]
    group_id = os.getenv("BBAGENT_KAFKA_GROUP", "bbagent-web")
    while True:
        try:
            async with AIOKafkaProducer(bootstrap_servers=bootstrap, acks="all") as producer:
                async with AIOKafkaConsumer(
                    "ui.events", bootstrap_servers=bootstrap, group_id=group_id,
                    auto_offset_reset="earliest", enable_auto_commit=False,
                ) as consumer:
                    while True:
                        for item in DB.execute("SELECT * FROM outbox ORDER BY rowid LIMIT 20").fetchall():
                            event = json.loads(item["body"])
                            await producer.send_and_wait("ui.commands", item["body"].encode(), key=event["run_id"].encode())
                            with DB:
                                DB.execute("DELETE FROM outbox WHERE id=?", (item["id"],))
                        batches = await consumer.getmany(timeout_ms=300, max_records=50)
                        for batch in batches.values():
                            for message in batch:
                                try:
                                    event = json.loads(message.value)
                                    if not isinstance(event, dict) or event.get("type") != "RunUpdated" or event.get("schema_version") != 1:
                                        continue
                                    data = event["payload"]
                                    if not isinstance(data, dict):
                                        continue
                                    version = int(data["version"])
                                    row = DB.execute(
                                        "SELECT * FROM runs WHERE id=? AND trace=?", (event["run_id"], event["trace_id"])
                                    ).fetchone()
                                    if row is None:
                                        continue
                                    current = json.loads(row["data"])
                                    if version <= current.get("upstream_version", -1):
                                        continue
                                    with DB:
                                        replace(row, normalize_run_updated(current, data))
                                except (KeyError, ValueError, TypeError, json.JSONDecodeError):
                                    continue
                        if batches:
                            await consumer.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Kafka bridge disconnected")
            await asyncio.sleep(2)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(bridge()) if BROKERS else None
    yield
    if task:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


docs_enabled = (not BROKERS) or os.getenv("BBAGENT_ENABLE_DOCS", "").strip().lower() in ("1", "true", "yes")
app = FastAPI(
    title="BBAgent Web",
    lifespan=lifespan,
    docs_url="/docs" if docs_enabled else None,
    redoc_url="/redoc" if docs_enabled else None,
    openapi_url="/openapi.json" if docs_enabled else None,
)


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException):
    detail = exc.detail if isinstance(exc.detail, str) else "Не удалось выполнить запрос."
    return JSONResponse(status_code=exc.status_code, content={"detail": detail, "code": f"HTTP_{exc.status_code}"})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"detail": "Проверьте корректность введённых данных.", "code": "VALIDATION_ERROR"},
    )


@app.exception_handler(sqlite3.Error)
async def sqlite_error_handler(request: Request, exc: sqlite3.Error):
    logger.exception("Database error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=503,
        content={"detail": "Временная ошибка хранилища. Повторите попытку.", "code": "STORAGE_ERROR"},
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Внутренняя ошибка сервиса. Попробуйте ещё раз.", "code": "INTERNAL_ERROR"},
    )


@app.get("/health")
async def health():
    return {"service": "web", "status": "ok"}


@app.get("/health/ready")
async def health_ready():
    DB.execute("SELECT 1").fetchone()
    return {"service": "web", "status": "ready", "mode": "kafka" if BROKERS else "demo"}


async def _resolve_profile_bearer(token: str) -> tuple[str, str, str, bool]:
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            res = await client.get(
                f"{PROFILE_URL}/api/v1/users/me",
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError:
        raise HTTPException(503, "Сервис профилей временно недоступен.")
    if res.status_code in (401, 403):
        raise HTTPException(401, "Сессия истекла. Войдите снова.")
    if res.status_code >= 500:
        raise HTTPException(503, "Сервис профилей временно недоступен.")
    try:
        profile = res.json()
    except ValueError:
        raise HTTPException(502, "Некорректный ответ сервиса профилей.")
    sub = str(profile.get("sub") or "").strip()
    if not sub:
        raise HTTPException(401, "Укажите активный профиль через приложение.")

    claims = _jwt_claims(token)
    roles = set(claims.get("realm_access", {}).get("roles", [])) if isinstance(claims.get("realm_access"), dict) else set()
    actor = str(claims.get("bank_user_id") or sub).strip()
    client_id = str(claims.get("bank_client_id") or "").strip()
    if not client_id.isascii() or not client_id.isdecimal():
        raise HTTPException(401, "Укажите активный профиль через приложение.")
    can_sign = bool(SIGNER_ROLES & roles) and actor.isascii() and actor.isdecimal()
    return sub, actor, client_id, can_sign


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=128)


@app.post("/auth/login")
async def login(body: LoginBody, request: Request, response: Response):
    if not BROKERS:
        return await open_session(request, response)
    token_url = os.getenv("BBAGENT_KEYCLOAK_TOKEN_URL", "").strip()
    client_id = os.getenv("BBAGENT_KEYCLOAK_CLIENT_ID", "").strip()
    client_secret = os.getenv("BBAGENT_KEYCLOAK_CLIENT_SECRET", "").strip()
    if not token_url or not client_id or not PROFILE_URL:
        raise HTTPException(503, "Аутентификация через Keycloak не настроена.")
    form = {
        "grant_type": "password",
        "client_id": client_id,
        "username": body.username.strip(),
        "password": body.password,
        "scope": "openid profile email",
    }
    if client_secret:
        form["client_secret"] = client_secret
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            token_res = await client.post(token_url, data=form)
    except httpx.HTTPError:
        raise HTTPException(503, "Сервис аутентификации временно недоступен.")
    if token_res.status_code in (400, 401, 403):
        raise HTTPException(401, "Неверный логин или пароль.")
    if token_res.status_code >= 500:
        raise HTTPException(503, "Сервис аутентификации временно недоступен.")
    try:
        access_token = str(token_res.json().get("access_token") or "").strip()
    except ValueError:
        raise HTTPException(502, "Некорректный ответ сервиса аутентификации.")
    if not access_token:
        raise HTTPException(401, "Токен доступа не получен.")
    owner_id, actor, client_num, can_sign = await _resolve_profile_bearer(access_token)
    sid, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    with DB:
        DB.execute(
            "INSERT INTO sessions(id, actor, client, can_sign, csrf, owner_id, access_token) VALUES (?,?,?,?,?,?,?)",
            (sid, actor, client_num, int(can_sign), csrf, owner_id, access_token),
        )
    response.set_cookie(COOKIE, sid, httponly=True, samesite="strict", secure=_cookie_secure(request))
    return dict(csrf=csrf, demo=False, can_sign=can_sign, balance=None)


@app.get("/session")
async def open_session(request: Request, response: Response):
    try:
        row = session(request)
    except HTTPException:
        access_token = None
        if BROKERS:
            gateway_secret = os.getenv("BBAGENT_GATEWAY_SECRET", "")
            supplied_secret = request.headers.get("x-gateway-secret", "")
            bearer = _extract_bearer(request.headers.get("authorization"))
            if gateway_secret and secrets.compare_digest(gateway_secret, supplied_secret):
                actor = request.headers.get("x-actor-id")
                client = request.headers.get("x-client-id")
                if not actor or not client or not actor.isascii() or not actor.isdecimal() or not client.isascii() or not client.isdecimal():
                    raise HTTPException(401, "Укажите активный профиль через приложение.")
                owner_id = request.headers.get("x-owner-id", "").strip() or actor
                can_sign = request.headers.get("x-can-sign") == "true"
                access_token = bearer or request.headers.get("x-access-token") or None
            elif bearer and PROFILE_URL:
                owner_id, actor, client, can_sign = await _resolve_profile_bearer(bearer)
                access_token = bearer
            else:
                raise HTTPException(401, "Откройте банковскую сессию через приложение.")
        else:
            actor, client, can_sign = str(uuid4()), "demo-client", True
            owner_id = actor
        sid, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with DB:
            DB.execute(
                "INSERT INTO sessions(id, actor, client, can_sign, csrf, owner_id, access_token) VALUES (?,?,?,?,?,?,?)",
                (sid, actor, client, int(can_sign), csrf, owner_id, access_token),
            )
        response.set_cookie(COOKIE, sid, httponly=True, samesite="strict", secure=_cookie_secure(request))
        row = DB.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
    return dict(csrf=row["csrf"], demo=not BROKERS, can_sign=bool(row["can_sign"]),
                balance=row["balance"] if not BROKERS else None)


class Chat(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    continuation_id: str | None = None


@app.post("/chat", status_code=202)
async def chat(body: Chat, request: Request, idempotency_key: str = Header(min_length=8, max_length=128)):
    row = verify(request)
    existing = DB.execute("SELECT id FROM runs WHERE owner=? AND request_key=?", (row["id"], idempotency_key)).fetchone()
    if existing:
        return {"run_id": existing["id"]}
    if not body.message.strip():
        raise HTTPException(422, "Введите запрос.")
    previous = json.loads(owned(row["id"], body.continuation_id)["data"]) if body.continuation_id else None
    run_id, trace = str(uuid4()), str(uuid4())
    data = dict(status="working", answer="Обрабатываем запрос…")
    version = 0
    if not BROKERS:
        declined = body.message.strip().lower().rstrip(".!") in {"нет", "отмени", "отмена", "отменить платёж"}
        if declined and previous and previous.get("status") == "waiting_confirmation":
            payment = previous["payment"]
            await cancel(payment["id"], Version(version=payment["version"]), request)
            data = dict(status="cancelled", answer="Черновик отменён. Платёж не отправлен.",
                        trace=[dict(operation="Отмена черновика", outcome="Запрошена пользователем")])
        else:
            data = run_demo(body.message, Decimal(row["balance"]), previous)
        version = 1
    data["message"] = body.message
    owner_id = row["owner_id"] or row["actor"]
    with DB:
        DB.execute("INSERT INTO runs VALUES (?,?,?,?,?,?)", (run_id, row["id"], idempotency_key, version, trace, json.dumps(data)))
        if BROKERS:
            emit("ChatSubmitted", owned(row["id"], run_id), dict(
                command_id=idempotency_key,
                owner_id=f"client:{row['client']}:{owner_id}",
                message=body.message,
                **({"continuation_id": body.continuation_id} if previous is not None else {}),
            ))
    return {"run_id": run_id}


@app.get("/runs")
async def history(request: Request):
    row = session(request)
    runs = DB.execute("SELECT * FROM runs WHERE owner=? ORDER BY rowid DESC LIMIT 50", (row["id"],)).fetchall()
    return [snapshot(item) for item in reversed(runs)]


@app.get("/runs/{run_id}")
async def get_run(run_id: str, request: Request):
    return snapshot(owned(session(request)["id"], run_id))


@app.get("/runs/{run_id}/events")
async def events(run_id: str, request: Request, after: int = -1):
    owner = session(request)["id"]
    owned(owner, run_id)
    try:
        after = max(after, int(request.headers.get("last-event-id", "-1")))
    except ValueError:
        pass

    async def stream():
        version = after
        idle_ticks = 0
        yield "retry: 1500\n\n"
        while not await request.is_disconnected():
            try:
                row = owned(owner, run_id)
            except HTTPException:
                break
            if row["version"] > version:
                version = row["version"]
                idle_ticks = 0
                yield f"id: {version}\nevent: RunUpdated\ndata: {json.dumps(snapshot(row))}\n\n"
            else:
                idle_ticks += 1
                if idle_ticks >= 4:
                    idle_ticks = 0
                    yield ": heartbeat\n\n"
            await asyncio.sleep(0.25)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class Version(BaseModel):
    version: int = Field(ge=1)


class Confirmation(Version):
    token: str = Field(min_length=1, max_length=128)
    code: str = Field(pattern=r"^\d{6}$")


def sign_permission(row):
    if not row["can_sign"]:
        raise HTTPException(403, "У текущего пользователя нет права подписи.")


def eligible(data, payment, version):
    if payment["version"] != version or data["status"] != "waiting_confirmation":
        raise HTTPException(409, "Карточка устарела. Обновите состояние платежа.")


def bank_headers(actor=None):
    token = (actor["access_token"] if actor and "access_token" in actor.keys() and actor["access_token"] else None) or os.getenv("BBAGENT_BANK_TOKEN", "")
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _parse_int_id(value: str | None, error_message: str) -> int:
    if not value or not value.isascii() or not value.isdecimal() or int(value) <= 0:
        raise HTTPException(403, error_message)
    return int(value)


def _resolve_otp_target(client_id: str, document_id: str) -> tuple[str, bool]:
    explicit = (os.getenv("BBAGENT_BANK_OTP_URL") or os.getenv("BBAGENT_OTP_URL") or "").strip()
    if explicit:
        url = explicit.format(client_id=quote(client_id, safe=""), document_id=quote(document_id, safe=""))
        is_bank_otp = "/api/v1/clients/" in url and url.rstrip("/").endswith("/otp")
        return url, is_bank_otp
    if BANK_URL:
        return f"{BANK_URL}/api/v1/clients/{quote(client_id, safe='')}/documents/{quote(document_id, safe='')}/otp", True
    raise HTTPException(503, "Доставка SMS пока недоступна.")


@app.post("/payments/{payment_id}/challenge")
async def challenge(payment_id: str, body: Version, request: Request):
    actor = verify(request)
    sign_permission(actor)
    row, data, payment = find_payment(actor["id"], payment_id)
    eligible(data, payment, body.version)
    token, expires = secrets.token_urlsafe(32), time.time() + 180
    if BROKERS:
        signer_id = _parse_int_id(actor["actor"], "В профиле отсутствует идентификатор подписанта.")
        _parse_int_id(actor["client"], "В профиле отсутствует идентификатор клиента.")
        bank_doc_id = str(payment.get("document_id") or payment_id)
        delivery_url, is_bank_otp = _resolve_otp_target(actor["client"], bank_doc_id)
        payload = {"signerId": signer_id} if is_bank_otp else {
            "documentId": bank_doc_id,
            "signerId": actor["actor"],
            "version": body.version,
            "clientId": actor["client"],
        }
        try:
            async with httpx.AsyncClient(timeout=8) as client:
                response = await client.post(
                    delivery_url,
                    json=payload,
                    headers=bank_headers(actor) | {"X-Request-ID": _valid_uuid(row["trace"])},
                )
                if response.status_code in (401, 403):
                    raise HTTPException(403, _extract_bank_error(response, "Банк не подтвердил право подписи."))
                if response.status_code == 409:
                    raise HTTPException(409, _extract_bank_error(response, "Документ не готов к подтверждению."))
                if response.status_code in (400, 404, 422):
                    raise HTTPException(422, _extract_bank_error(response, "Не удалось запросить SMS для этого документа."))
                response.raise_for_status()
        except httpx.HTTPError:
            raise HTTPException(502, "Не удалось запросить SMS. Повторите попытку.")
    with DB:
        DB.execute("INSERT OR REPLACE INTO challenges VALUES (?,?,?,?,?)",
                   (payment_id, actor["id"], body.version, token, expires))
    return dict(token=token, expires_in=180, demo_code="420156" if not BROKERS else None)


@app.post("/payments/{payment_id}/confirm")
async def confirm(payment_id: str, body: Confirmation, request: Request):
    actor = verify(request)
    sign_permission(actor)
    row, data, payment = find_payment(actor["id"], payment_id)
    saved = DB.execute("SELECT outcome FROM decisions WHERE payment=? AND version=?", (payment_id, body.version)).fetchone()
    if saved:
        return json.loads(saved["outcome"])
    eligible(data, payment, body.version)
    auth = DB.execute("SELECT * FROM challenges WHERE payment=? AND actor=?", (payment_id, actor["id"])).fetchone()
    if not auth or auth["version"] != body.version or auth["expires"] < time.time() or not secrets.compare_digest(auth["token"], body.token):
        raise HTTPException(409, "Подтверждение истекло. Запросите новый SMS-код.")

    if BROKERS:
        if not BANK_URL:
            raise HTTPException(503, "Банковский сервис не настроен.")
        signer_id = _parse_int_id(actor["actor"], "В профиле отсутствует идентификатор подписанта.")
        _parse_int_id(actor["client"], "В профиле отсутствует идентификатор клиента.")

    decision = str(uuid4())
    pending = dict(bank_status="Уточняем статус", decision_id=decision)
    if not BROKERS and body.code != "420156":
        with DB:
            DB.execute("DELETE FROM challenges WHERE payment=?", (payment_id,))
        raise HTTPException(422, "Код неверный. Запросите новый SMS-код.")
    with DB:
        DB.execute("DELETE FROM challenges WHERE payment=?", (payment_id,))
        DB.execute("INSERT INTO decisions VALUES (?,?,?)", (payment_id, body.version, json.dumps(pending)))
        if BROKERS:
            replace(row, data | dict(status="submitting", answer="Ожидаем ответ банка…"))
    balance = None
    if BROKERS:
        client_id = quote(actor["client"], safe="")
        bank_doc_id = str(payment.get("document_id") or payment_id)
        document_id = quote(bank_doc_id, safe="")
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.post(
                    f"{BANK_URL}/api/v1/clients/{client_id}/documents/{document_id}/sign",
                    json=dict(signerId=signer_id, signType="OTP_SMS", signature=body.code),
                    headers=bank_headers(actor) | {"X-Request-ID": _valid_uuid(row["trace"]), "X-Idempotency-Key": decision},
                )
                if response.status_code in (400, 401, 403, 404, 409, 422):
                    with DB:
                        DB.execute("DELETE FROM decisions WHERE payment=? AND version=?", (payment_id, body.version))
                        replace(row, data)
                    msg = _extract_bank_error(response, "Банк отклонил подпись. Проверьте полномочия и запросите новый код.")
                    status_code = 403 if response.status_code in (401, 403) else 409 if response.status_code == 409 else 422
                    raise HTTPException(status_code, msg)
                response.raise_for_status()
                result = response.json()
                status = result["status"]
                bank_status = status["name"] if isinstance(status, dict) else status
                if not isinstance(bank_status, str) or not bank_status.strip():
                    raise ValueError("Invalid bank status")
                outcome = dict(
                    bank_status=bank_status,
                    signed_at=result.get("signed_at") or result.get("signedAt") or now(),
                    confirmed_at=now(),
                    decision_id=decision,
                )
                if result.get("account_balance_after") is not None:
                    outcome["balance"] = str(result["account_balance_after"])
        except (httpx.HTTPError, ValueError, KeyError):
            with DB:
                emit("PaymentStatusRequested", row, dict(command_id=decision, payment_id=payment_id, draft_version=body.version))
            return pending
    else:
        balance = Decimal(actor["balance"]) - Decimal(payment["total"])
        if balance < Decimal(payment.get("reserve", "0")):
            with DB:
                DB.execute("DELETE FROM decisions WHERE payment=? AND version=?", (payment_id, body.version))
                replace(row, data | dict(status="failed", answer="С момента подготовки остаток изменился. Подготовьте новый черновик."))
            raise HTTPException(409, "Недостаточно средств для этого платежа.")
        outcome = dict(bank_status="Принят банком", signed_at=now(), decision_id=decision, balance=f"{balance:.2f}")
    with DB:
        if balance is not None:
            DB.execute("UPDATE sessions SET balance=? WHERE id=?", (outcome["balance"], actor["id"]))
        DB.execute("UPDATE decisions SET outcome=? WHERE payment=? AND version=?",
                   (json.dumps(outcome), payment_id, body.version))
        latest = owned(actor["id"], row["id"])
        current = json.loads(latest["data"])
        trace = current.get("trace", []) + [
            dict(operation="POST /sign", outcome=outcome["bank_status"], at=outcome.get("signed_at"), decision_id=decision)
        ]
        if BROKERS:
            if outcome["bank_status"] in REJECTED_BANK_STATUSES:
                next_status = "failed"
            elif outcome["bank_status"] in FINAL_BANK_STATUSES:
                next_status = "complete"
            else:
                next_status = "submitting"
        else:
            next_status = "complete"
        replace(latest, current | outcome | dict(status=next_status, answer=outcome["bank_status"], trace=trace))
        if BROKERS:
            emit("PaymentApproved", row, dict(
                command_id=decision,
                payment_id=payment_id,
                draft_version=body.version,
                decision_id=decision,
            ))
    return outcome


class Change(Version):
    purpose: str = Field(min_length=1, max_length=200)


@app.post("/payments/{payment_id}/cancel")
async def cancel(payment_id: str, body: Version, request: Request):
    actor = verify(request)
    row, data, payment = find_payment(actor["id"], payment_id)
    eligible(data, payment, body.version)
    with DB:
        DB.execute("DELETE FROM challenges WHERE payment=?", (payment_id,))
        if BROKERS:
            emit("CancelDraft", row, dict(command_id=str(uuid4()), payment_id=payment_id, draft_version=body.version))
        replace(row, data | dict(status="submitting" if BROKERS else "cancelled",
                                 answer="Запрошена отмена черновика." if BROKERS else "Черновик отменён. Платёж не отправлен.",
                                 trace=data.get("trace", []) + [dict(operation="Отмена черновика", outcome="Запрошена пользователем")]))
    return {"ok": True}


async def _edit_payment(payment_id: str, body: Change, request: Request):
    actor = verify(request)
    row, data, payment = find_payment(actor["id"], payment_id)
    eligible(data, payment, body.version)
    cleaned_purpose = body.purpose.strip()
    if not cleaned_purpose:
        raise HTTPException(422, "Укажите назначение платежа.")
    with DB:
        DB.execute("DELETE FROM challenges WHERE payment=?", (payment_id,))
        if BROKERS:
            emit("EditDraft", row, dict(
                command_id=str(uuid4()),
                payment_id=payment_id,
                draft_version=body.version,
                changes={"purpose": cleaned_purpose},
            ))
            replace(row, data | dict(status="submitting", answer="Обновляем реквизиты…"))
        else:
            replace(row, data | dict(payment=payment | dict(purpose=cleaned_purpose, version=body.version + 1)))
    return {"ok": True}


@app.patch("/payments/{payment_id}")
async def edit(payment_id: str, body: Change, request: Request):
    return await _edit_payment(payment_id, body, request)


@app.post("/payments/{payment_id}/edit")
async def edit_post(payment_id: str, body: Change, request: Request):
    return await _edit_payment(payment_id, body, request)


distribution = Path(__file__).resolve().parents[1] / "dist"
if distribution.is_dir():
    app.mount("/", StaticFiles(directory=distribution, html=True), name="frontend")
