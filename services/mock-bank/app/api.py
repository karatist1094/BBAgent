from __future__ import annotations

import json
import logging
import re
import threading
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal, InvalidOperation
from time import perf_counter
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.errors import BankError, error_response
from app.profile_grpc.client import ProfileGrpcClient, ProfileIdentityClient
from app.schemas import (
    ClockInput,
    CreateDocumentInput,
    FaultInput,
    OtpIssueInput,
    PatchDocumentInput,
    ResetInput,
    SignaturePolicyInput,
    SignDocumentInput,
    StatusInput,
)
from app.security import BankUser, current_bank_user, require_bank_admin, require_bank_user
from app.store import BankStore

api = APIRouter(
    prefix="/api/v1",
    tags=["Bank API"],
    dependencies=[Depends(require_bank_user)],
)
admin = APIRouter(
    prefix="/admin",
    tags=["Mock controls"],
    dependencies=[Depends(require_bank_admin)],
)
access_logger = logging.getLogger("mock_bank.access")
error_logger = logging.getLogger("mock_bank.error")
IBAN_IN_PATH = re.compile(r"BY[A-Z0-9]{26}")
logging.basicConfig(level=logging.INFO, format="%(message)s")
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["100/minute"],
    headers_enabled=True,
    storage_uri="memory://",
)


def _request_id(request: Request) -> str:
    return str(request.state.request_id)


def _store(request: Request) -> BankStore:
    application = request.app
    if application.state.bank_store is None:
        with application.state.store_lock:
            if application.state.bank_store is None:
                application.state.bank_store = BankStore()
    return application.state.bank_store


def _authorize_client(request: Request, client_id: int) -> BankUser:
    user = current_bank_user(request)
    if user.bank_client_id != client_id:
        raise BankError(
            403,
            "BANK_CLIENT_FORBIDDEN",
            "Пользователь не имеет доступа к данным этого банковского клиента",
        )
    return user


def _enforce_sign_limit(
    request: Request,
    client_id: int,
    document_id: int,
    user: BankUser,
) -> None:
    if not user.sign_limit:
        raise BankError(
            403, "SIGN_LIMIT_NOT_CONFIGURED", "В профиле подписанта не задан лимит подписи"
        )
    document = _store(request).get_document(client_id, document_id)
    attributes = {item["enumName"]: item.get("value") for item in document["attributes"]}
    try:
        amount = Decimal(str(attributes["COMMON_COLUMNS_AMOUNT"]))
        sign_limit = Decimal(user.sign_limit)
    except (KeyError, InvalidOperation, ValueError) as exc:
        raise BankError(
            403, "INVALID_SIGNING_PROFILE", "Некорректный лимит подписи в профиле"
        ) from exc
    if amount > sign_limit:
        raise BankError(403, "SIGN_LIMIT_EXCEEDED", "Сумма превышает лимит подписи пользователя")


@api.get("/clients/{client_id}", summary="Get client profile and owned accounts")
def get_client(client_id: int, request: Request) -> dict:
    _store(request).consume_fault("clients.get")
    _authorize_client(request, client_id)
    return _store(request).client(client_id)


@api.get("/clients/{client_id}/counterparties", summary="Search a client's counterparties")
def get_counterparties(
    client_id: int,
    request: Request,
    name: str | None = Query(default=None, max_length=120),
    unp: str | None = Query(default=None, max_length=32),
) -> list[dict]:
    _store(request).consume_fault("counterparties.list")
    _authorize_client(request, client_id)
    return _store(request).client_counterparties(client_id, name=name, unp=unp)


@api.get("/accounts/{account_number}/balance", summary="Get current account balance")
def get_balance(account_number: str, request: Request) -> dict:
    _store(request).consume_fault("balance.get")
    result = _store(request).balance(account_number)
    _authorize_client(request, int(result["clientId"]))
    return result


@api.get("/clients/{client_id}/documents", summary="List payment documents / statement")
def get_documents(
    client_id: int,
    request: Request,
    doc_type: Annotated[str | None, Query(alias="docType", max_length=40)] = None,
    status_id: Annotated[int | None, Query(alias="statusId", ge=0)] = None,
    date_from: Annotated[date | None, Query(alias="dateFrom")] = None,
    date_to: Annotated[date | None, Query(alias="dateTo")] = None,
    is_favorite: Annotated[bool | None, Query(alias="isFavorite")] = None,
    account_number: Annotated[str | None, Query(alias="accountNumber", max_length=34)] = None,
    counterparty: Annotated[str | None, Query(max_length=120)] = None,
    direction: Annotated[str | None, Query(pattern="^(IN|OUT)$")] = None,
    min_amount: Annotated[Decimal | None, Query(alias="minAmount", ge=0)] = None,
    max_amount: Annotated[Decimal | None, Query(alias="maxAmount", ge=0)] = None,
    text: Annotated[str | None, Query(max_length=210)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict]:
    _store(request).consume_fault("documents.list")
    _authorize_client(request, client_id)
    if date_from and date_to and date_from > date_to:
        raise BankError(400, "INVALID_DATE_RANGE", "dateFrom не может быть позже dateTo")
    return _store(request).list_documents(
        client_id,
        doc_type=doc_type,
        status_id=status_id,
        date_from=date_from,
        date_to=date_to,
        is_favorite=is_favorite,
        account_number=account_number,
        counterparty=counterparty,
        direction=direction,
        min_amount=min_amount,
        max_amount=max_amount,
        text=text,
        limit=limit,
        offset=offset,
    )


@api.post("/clients/{client_id}/documents", status_code=201, summary="Create a payment draft")
def create_document(
    client_id: int,
    body: CreateDocumentInput,
    request: Request,
    idempotency_key: Annotated[str | None, Header(alias="X-Idempotency-Key")] = None,
) -> JSONResponse:
    _store(request).consume_fault("documents.create")
    user = _authorize_client(request, client_id)
    if user.bank_user_id <= 0 or body.customerCreatorId != user.bank_user_id:
        raise BankError(
            403,
            "CREATOR_MISMATCH",
            "Создатель документа не совпадает с профилем пользователя",
        )
    if not idempotency_key:
        raise BankError(
            400, "IDEMPOTENCY_KEY_REQUIRED", "Отсутствует обязательный X-Idempotency-Key"
        )
    status_code, result, replayed = _store(request).create_document(
        client_id,
        body.model_dump(),
        idempotency_key,
        _request_id(request),
        user.position_id or None,
        user.user_id,
    )
    headers = {"Location": f"/api/v1/clients/{client_id}/documents/{result['id']}"}
    if replayed:
        headers["Idempotent-Replay"] = "true"
    return JSONResponse(status_code=status_code, content=result, headers=headers)


@api.get("/clients/{client_id}/documents/{document_id}", summary="Get a payment document")
def get_document(client_id: int, document_id: int, request: Request) -> dict:
    _store(request).consume_fault("documents.get")
    _authorize_client(request, client_id)
    return _store(request).get_document(client_id, document_id)


@api.patch("/clients/{client_id}/documents/{document_id}", summary="Update a payment draft")
def patch_document(
    client_id: int,
    document_id: int,
    body: PatchDocumentInput,
    request: Request,
) -> dict:
    _store(request).consume_fault("documents.patch")
    user = _authorize_client(request, client_id)
    return _store(request).patch_document(
        client_id,
        document_id,
        body.model_dump(exclude_none=True),
        _request_id(request),
        user.user_id,
    )


@api.post(
    "/clients/{client_id}/documents/{document_id}/otp",
    status_code=201,
    summary="Issue a synthetic one-time SMS code for a signer",
)
def issue_otp(
    client_id: int,
    document_id: int,
    body: OtpIssueInput,
    request: Request,
) -> JSONResponse:
    _store(request).consume_fault("documents.otp")
    user = _authorize_client(request, client_id)
    if not user.can_sign:
        raise BankError(403, "SIGNATURE_PERMISSION_REQUIRED", "У пользователя нет права подписи")
    if user.bank_user_id <= 0 or body.signerId != user.bank_user_id:
        raise BankError(403, "SIGNER_MISMATCH", "Подписант не совпадает с профилем пользователя")
    _enforce_sign_limit(request, client_id, document_id, user)
    result = _store(request).issue_otp(
        client_id, document_id, body.signerId, _request_id(request), user.user_id
    )
    return JSONResponse(status_code=201, content=result)


@api.post(
    "/clients/{client_id}/documents/{document_id}/sign",
    summary="Record human signature and submit to bank",
)
def sign_document(
    client_id: int,
    document_id: int,
    body: SignDocumentInput,
    request: Request,
    idempotency_key: Annotated[str | None, Header(alias="X-Idempotency-Key")] = None,
) -> JSONResponse:
    _store(request).consume_fault("documents.sign")
    user = _authorize_client(request, client_id)
    if not user.can_sign:
        raise BankError(403, "SIGNATURE_PERMISSION_REQUIRED", "У пользователя нет права подписи")
    if user.bank_user_id <= 0 or body.signerId != user.bank_user_id:
        raise BankError(403, "SIGNER_MISMATCH", "Подписант не совпадает с профилем пользователя")
    if body.postClientSignerId is not None and body.postClientSignerId != user.position_id:
        raise BankError(
            403,
            "SIGNING_POSITION_MISMATCH",
            "Должность подписанта не совпадает с профилем пользователя",
        )
    _enforce_sign_limit(request, client_id, document_id, user)
    if not idempotency_key:
        raise BankError(
            400, "IDEMPOTENCY_KEY_REQUIRED", "Отсутствует обязательный X-Idempotency-Key"
        )
    signature_body = body.model_dump(exclude_none=True)
    signature_body["signerId"] = user.bank_user_id
    if user.position_id > 0:
        signature_body["postClientSignerId"] = user.position_id
    status_code, result, replayed = _store(request).sign_document(
        client_id,
        document_id,
        signature_body,
        idempotency_key,
        _request_id(request),
        user.user_id,
    )
    headers = {"Idempotent-Replay": "true"} if replayed else None
    return JSONResponse(status_code=status_code, content=result, headers=headers)


@api.get("/clients/{client_id}/obligations", summary="Get synthetic upcoming tax obligations")
def get_obligations(client_id: int, request: Request) -> list[dict]:
    _store(request).consume_fault("obligations.list")
    _authorize_client(request, client_id)
    return _store(request).obligations_for(client_id)


@api.get("/accounts/{account_number}/transactions", summary="List account movements")
def get_transactions(
    account_number: str,
    request: Request,
    date_from: Annotated[date | None, Query(alias="dateFrom")] = None,
    date_to: Annotated[date | None, Query(alias="dateTo")] = None,
    direction: Annotated[str | None, Query(pattern="^(IN|OUT)$")] = None,
    counterparty: Annotated[str | None, Query(max_length=120)] = None,
    min_amount: Annotated[Decimal | None, Query(alias="minAmount", ge=0)] = None,
    max_amount: Annotated[Decimal | None, Query(alias="maxAmount", ge=0)] = None,
    text: Annotated[str | None, Query(max_length=210)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict]:
    _store(request).consume_fault("transactions.list")
    balance = _store(request).balance(account_number)
    _authorize_client(request, int(balance["clientId"]))
    if date_from and date_to and date_from > date_to:
        raise BankError(400, "INVALID_DATE_RANGE", "dateFrom не может быть позже dateTo")
    return _store(request).transactions(
        account_number,
        date_from=date_from,
        date_to=date_to,
        direction=direction,
        counterparty=counterparty,
        min_amount=min_amount,
        max_amount=max_amount,
        text=text,
        limit=limit,
        offset=offset,
    )


@admin.get("/clock", summary="Read simulator date")
def get_clock(request: Request) -> dict:
    return {"today": _store(request).today()}


@admin.post("/clock", summary="Set simulator date")
def set_clock(body: ClockInput, request: Request) -> dict:
    return _store(request).set_today(body.today)


@admin.post("/faults", summary="Inject one or more simulated HTTP failures")
def inject_fault(body: FaultInput, request: Request) -> dict:
    return _store(request).inject_fault(body.operation, body.statusCode, body.count, body.message)


@admin.delete("/faults", summary="Clear all injected failures")
def clear_faults(request: Request) -> dict:
    _store(request).clear_faults()
    return {"cleared": True}


@admin.post("/reset", summary="Reset deterministic archive fixtures")
def reset_bank(body: ResetInput, request: Request) -> dict:
    return _store(request).reset(body.scenario)


@admin.post("/scenarios/{scenario}", summary="Load a reproducible demo balance scenario")
def load_scenario(scenario: str, request: Request) -> dict:
    return _store(request).reset(scenario)


@admin.post("/documents/{document_id}/status", summary="Simulate a later actual bank status")
def update_actual_status(
    document_id: int,
    body: StatusInput,
    request: Request,
) -> dict:
    user = current_bank_user(request)
    return _store(request).set_document_status(
        document_id,
        body.statusId,
        _request_id(request),
        body.businessDescription,
        body.executionReference,
        user.user_id,
    )


@admin.post(
    "/documents/{document_id}/signature-policy",
    summary="Configure demo one/two-person signature policy",
)
def set_signature_policy(
    document_id: int,
    body: SignaturePolicyInput,
    request: Request,
) -> dict:
    user = current_bank_user(request)
    return _store(request).set_signature_policy(
        document_id, body.requiredSignatures, _request_id(request), user.user_id
    )


@admin.get("/audit", summary="Read append-only mock audit events")
def get_audit(request: Request, limit: int = Query(default=100, ge=1, le=500)) -> list[dict]:
    return _store(request).audit_events(limit=limit)


def create_app(
    store: BankStore | None = None,
    profile_identity_client: ProfileIdentityClient | None = None,
) -> FastAPI:
    owns_store = store is None
    owns_profile_client = profile_identity_client is None

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        if application.state.bank_store is None:
            application.state.bank_store = BankStore()
        if application.state.profile_identity_client is None:
            application.state.profile_identity_client = ProfileGrpcClient()
        try:
            yield
        finally:
            if owns_store and application.state.bank_store is not None:
                application.state.bank_store.close()
                application.state.bank_store = None
            if owns_profile_client and application.state.profile_identity_client is not None:
                await application.state.profile_identity_client.close()
                application.state.profile_identity_client = None

    app = FastAPI(
        title="BBAgent Mock Bank API",
        version="1.0.0",
        lifespan=lifespan,
        description=(
            "Синтетический банковский API. Пользователь и банковский клиент проверяются "
            "через profile-service по gRPC. Реальные переводы не выполняются."
        ),
    )
    app.state.bank_store = store
    app.state.profile_identity_client = profile_identity_client
    app.state.store_lock = threading.Lock()
    app.state.limiter = limiter
    app.add_middleware(SlowAPIMiddleware)
    app.include_router(api)
    app.include_router(admin)

    @app.get("/health", tags=["Health"])
    def health() -> dict[str, str]:
        return {"service": "mock-bank", "status": "ok"}

    @app.get("/health/ready", tags=["Health"])
    async def readiness(request: Request) -> dict[str, str]:
        profile_client: ProfileIdentityClient = request.app.state.profile_identity_client
        if not await profile_client.ready():
            raise BankError(
                503,
                "PROFILE_SERVICE_UNAVAILABLE",
                "Profile-service gRPC не отвечает",
            )
        return {"service": "mock-bank", "status": "ready", "profileService": "ready"}

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        supplied = request.headers.get("X-Request-ID")
        if request.url.path.startswith("/api/v1/") and not supplied:
            return error_response(
                request,
                BankError(
                    400, "REQUEST_ID_REQUIRED", "Отсутствует обязательный заголовок X-Request-ID"
                ),
            )
        if supplied:
            try:
                request_id = str(UUID(supplied))
            except ValueError:
                return error_response(
                    request,
                    BankError(400, "INVALID_REQUEST_ID", "X-Request-ID должен быть UUID"),
                )
        else:
            request_id = str(uuid4())
        request.state.request_id = request_id
        started = perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        bank_user = getattr(request.state, "bank_user", None)
        access_logger.info(
            json.dumps(
                {
                    "event": "http_request",
                    "request_id": request_id,
                    "method": request.method,
                    "path": IBAN_IN_PATH.sub("BY…", request.url.path),
                    "status_code": response.status_code,
                    "duration_ms": round((perf_counter() - started) * 1000, 2),
                    "profile_user_id": getattr(bank_user, "user_id", None),
                    "bank_client_id": getattr(bank_user, "bank_client_id", None),
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
        return response

    @app.exception_handler(BankError)
    async def handle_bank_error(request: Request, exc: BankError) -> JSONResponse:
        return error_response(request, exc)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else "HTTP request failed"
        return error_response(
            request,
            BankError(exc.status_code, f"HTTP_{exc.status_code}", message),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'] if part != 'body')}: {error['msg']}"
            for error in exc.errors()
        )
        return error_response(
            request, BankError(400, "INVALID_REQUEST", details or "Некорректный запрос")
        )

    @app.exception_handler(RateLimitExceeded)
    async def handle_rate_limit(request: Request, exc: RateLimitExceeded) -> JSONResponse:
        return error_response(
            request,
            BankError(429, "RATE_LIMIT_EXCEEDED", "Слишком много запросов; повторите позже"),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        error_logger.exception(
            json.dumps(
                {
                    "event": "unhandled_error",
                    "request_id": getattr(request.state, "request_id", "unknown"),
                    "path": IBAN_IN_PATH.sub("BY…", request.url.path),
                    "error_type": type(exc).__name__,
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
        return error_response(
            request,
            BankError(500, "INTERNAL_ERROR", "Внутренняя ошибка mock-bank"),
        )

    return app


app = create_app()
