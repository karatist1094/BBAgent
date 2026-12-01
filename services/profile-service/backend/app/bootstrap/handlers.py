from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from slowapi.errors import RateLimitExceeded

from app.common.exceptions.base import BaseError
from app.common.exceptions.handler import exception_handler

EXCS = (BaseError, Exception, RateLimitExceeded, RequestValidationError, ValidationError)


def setup_handlers(app: FastAPI) -> None:
    for exc in EXCS:
        app.add_exception_handler(exc, exception_handler)


def setup_admin_handlers(admin_app: FastAPI) -> None:
    for exc in EXCS:
        admin_app.add_exception_handler(exc, exception_handler)
