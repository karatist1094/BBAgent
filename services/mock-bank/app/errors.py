from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus

from fastapi import Request
from fastapi.responses import JSONResponse


@dataclass(slots=True)
class BankError(Exception):
    status_code: int
    code: str
    message: str


def error_response(request: Request, error: BankError) -> JSONResponse:
    now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    return JSONResponse(
        status_code=error.status_code,
        headers={"WWW-Authenticate": "Bearer"} if error.status_code == 401 else None,
        content={
            "timestamp": now,
            "requestId": getattr(request.state, "request_id", "unknown"),
            "status": error.status_code,
            "error": HTTPStatus(error.status_code).phrase,
            "code": error.code,
            "message": error.message,
            "path": request.url.path,
        },
    )
