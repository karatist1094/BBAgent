from fastapi import status
from fastapi.requests import Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from slowapi.errors import RateLimitExceeded

from app.common.dtos.context import RequestContext
from app.common.exceptions.base import BaseError


def exception_handler(request: Request, exc: Exception) -> JSONResponse:
    request_context: RequestContext | None = getattr(
        request.state, "request_context", None
    )
    if request_context:
        request_id = request_context.request_id
    else:
        request_id = request.headers.get("X-Request-ID", "unknown")

    if isinstance(exc, BaseError):
        content = {
            "request-id": request_id,
            "path": request.url.path,
            "title": exc.title,
            "description": exc.description,
        }

        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            return JSONResponse(
                status_code=exc.status_code,
                content=content,
                headers={"WWW-Authenticate": "Bearer"},
            )

        return JSONResponse(status_code=exc.status_code, content=content)
    elif isinstance(exc, ValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "request-id": request_id,
                "path": request.url.path,
                "title": "ValidationError",
                "description": "The provided data is invalid. Please check the request body and try again",
            },
        )
    elif isinstance(exc, RateLimitExceeded):
        response = JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={
                "request-id": request_id,
                "path": request.url.path,
                "title": "RateLimitExceededError",
                "description": "Too many requests. Please try again later",
            },
        )

        response = request.app.state.limiter._inject_headers(
            response, request.state.view_rate_limit
        )

        return response
    else:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "request-id": request_id,
                "path": request.url.path,
                "title": "UnknownError",
                "description": "An unexpected error occurred",
            },
        )
