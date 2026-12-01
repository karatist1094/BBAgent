import asyncio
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
from uuid import uuid4

import httpx
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .demo import run_demo

BROKERS = os.getenv("BBAGENT_KAFKA")
BANK_URL = os.getenv("BBAGENT_BANK_URL", "").rstrip("/")
COOKIE = "bbagent_bank" if BROKERS else "bbagent"
DB = sqlite3.connect(os.getenv("BBAGENT_DB", "web-bank.sqlite3" if BROKERS else "web.sqlite3"), check_same_thread=False)
DB.row_factory = sqlite3.Row
DB.executescript("""
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, actor TEXT, client TEXT, can_sign INTEGER, csrf TEXT, balance TEXT DEFAULT '3000.00'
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


def now():
    return datetime.now(timezone.utc).isoformat()


def session(request):
    row = DB.execute("SELECT * FROM sessions WHERE id=?", (request.cookies.get(COOKIE),)).fetchone()
    if not row:
        raise HTTPException(401, "Откройте банковскую сессию.")
    return row


def verify(request):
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


async def bridge():
    from aiokafka import AIOKafkaConsumer, AIOKafkaProducer

    while True:
        try:
            async with AIOKafkaProducer(bootstrap_servers=BROKERS, acks="all") as producer:
                async with AIOKafkaConsumer(
                    "ui.events", bootstrap_servers=BROKERS, group_id="bbagent-web",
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
                                    if event["type"] != "RunUpdated" or event["schema_version"] != 1:
                                        continue
                                    data = event["payload"]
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
                                        replace(row, dict(message=current.get("message")) | data | dict(upstream_version=version))
                                except (KeyError, ValueError, TypeError):
                                    continue
                        if batches:
                            await consumer.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            logging.getLogger(__name__).exception("Kafka bridge disconnected")
            await asyncio.sleep(2)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(bridge()) if BROKERS else None
    yield
    if task:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


app = FastAPI(title="BBAgent Web", lifespan=lifespan)


@app.get("/session")
async def open_session(request: Request, response: Response):
    try:
        row = session(request)
    except HTTPException:
        if BROKERS:
            gateway_secret = os.getenv("BBAGENT_GATEWAY_SECRET", "")
            if not gateway_secret or not secrets.compare_digest(gateway_secret, request.headers.get("x-gateway-secret", "")):
                raise HTTPException(401, "Откройте банковскую сессию через приложение.")
            actor, client = request.headers.get("x-actor-id"), request.headers.get("x-client-id")
            if not actor or not client or not actor.isascii() or not actor.isdecimal() or not client.isascii() or not client.isdecimal():
                raise HTTPException(401, "Укажите активный профиль через приложение.")
            can_sign = request.headers.get("x-can-sign") == "true"
        else:
            actor, client, can_sign = str(uuid4()), "demo-client", True
        sid, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with DB:
            DB.execute("INSERT INTO sessions(id, actor, client, can_sign, csrf) VALUES (?,?,?,?,?)",
                       (sid, actor, client, can_sign, csrf))
        response.set_cookie(COOKIE, sid, httponly=True, samesite="strict", secure=bool(BROKERS))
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
    with DB:
        DB.execute("INSERT INTO runs VALUES (?,?,?,?,?,?)", (run_id, row["id"], idempotency_key, version, trace, json.dumps(data)))
        if BROKERS:
            emit("ChatSubmitted", owned(row["id"], run_id), dict(
                command_id=idempotency_key, message=body.message, client_id=row["client"],
                actor_id=row["actor"], continuation_id=body.continuation_id,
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
        yield "retry: 1500\n\n"
        while not await request.is_disconnected():
            row = owned(owner, run_id)
            if row["version"] > version:
                version = row["version"]
                yield f"id: {version}\nevent: RunUpdated\ndata: {json.dumps(snapshot(row))}\n\n"
            else:
                yield ": heartbeat\n\n"
            await asyncio.sleep(1)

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


@app.post("/payments/{payment_id}/challenge")
async def challenge(payment_id: str, body: Version, request: Request):
    actor = verify(request)
    sign_permission(actor)
    _, data, payment = find_payment(actor["id"], payment_id)
    eligible(data, payment, body.version)
    token, expires = secrets.token_urlsafe(32), time.time() + 180
    if BROKERS:
        delivery_url = os.getenv("BBAGENT_OTP_URL")
        if not delivery_url:
            raise HTTPException(503, "Доставка SMS пока недоступна.")
        try:
            async with httpx.AsyncClient(timeout=8) as client:
                response = await client.post(delivery_url, json=dict(
                    documentId=payment_id, signerId=actor["actor"], version=body.version, clientId=actor["client"],
                ), headers=bank_headers())
                response.raise_for_status()
        except httpx.HTTPError:
            raise HTTPException(502, "Не удалось запросить SMS. Повторите попытку.")
    with DB:
        DB.execute("INSERT OR REPLACE INTO challenges VALUES (?,?,?,?,?)",
                   (payment_id, actor["id"], body.version, token, expires))
    return dict(token=token, expires_in=180, demo_code="420156" if not BROKERS else None)


def bank_headers():
    return {"Authorization": "Bearer " + os.getenv("BBAGENT_BANK_TOKEN", "")}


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
        from urllib.parse import quote

        client_id = quote(actor["client"], safe="")
        document_id = quote(payment_id, safe="")
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.post(
                    f"{BANK_URL}/api/v1/clients/{client_id}/documents/{document_id}/sign",
                    json=dict(signerId=int(actor["actor"]), signType="OTP_SMS", signature=body.code, version=body.version),
                    headers=bank_headers() | {"X-Request-ID": row["trace"], "X-Idempotency-Key": decision},
                )
                if response.status_code in (400, 401, 403, 422):
                    with DB:
                        DB.execute("DELETE FROM decisions WHERE payment=? AND version=?", (payment_id, body.version))
                        replace(row, data)
                    raise HTTPException(422, "Банк отклонил подпись. Проверьте полномочия и запросите новый код.")
                response.raise_for_status()
                result = response.json()
                status = result["status"]
                bank_status = status["name"] if isinstance(status, dict) else status
                if not isinstance(bank_status, str):
                    raise ValueError("Invalid bank status")
                outcome = dict(bank_status=bank_status, signed_at=result.get("signed_at") or result.get("signedAt"), confirmed_at=now(), decision_id=decision)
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
        replace(latest, current | outcome | dict(status="complete", answer=outcome["bank_status"], trace=trace))
        if BROKERS:
            emit("PaymentApproved", row, outcome | dict(command_id=decision, payment_id=payment_id,
                                                        draft_version=body.version, actor_id=actor["actor"]))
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
            emit("PaymentCancelled", row, dict(command_id=str(uuid4()), payment_id=payment_id, draft_version=body.version))
        replace(row, data | dict(status="submitting" if BROKERS else "cancelled",
                                 answer="Запрошена отмена черновика." if BROKERS else "Черновик отменён. Платёж не отправлен.",
                                 trace=data.get("trace", []) + [dict(operation="Отмена черновика", outcome="Запрошена пользователем")]))
    return {"ok": True}


@app.patch("/payments/{payment_id}")
async def edit(payment_id: str, body: Change, request: Request):
    actor = verify(request)
    row, data, payment = find_payment(actor["id"], payment_id)
    eligible(data, payment, body.version)
    if not body.purpose.strip():
        raise HTTPException(422, "Укажите назначение платежа.")
    with DB:
        DB.execute("DELETE FROM challenges WHERE payment=?", (payment_id,))
        if BROKERS:
            emit("PaymentEdited", row, dict(command_id=str(uuid4()), payment_id=payment_id,
                                           draft_version=body.version, purpose=body.purpose))
            replace(row, data | dict(status="submitting", answer="Обновляем реквизиты…"))
        else:
            replace(row, data | dict(payment=payment | dict(purpose=body.purpose.strip(), version=body.version + 1)))
    return {"ok": True}


distribution = Path(__file__).resolve().parents[1] / "dist"
if distribution.is_dir():
    app.mount("/", StaticFiles(directory=distribution, html=True), name="frontend")