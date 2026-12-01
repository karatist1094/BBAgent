from fastapi import FastAPI
from slowapi.middleware import SlowAPIMiddleware

from app.infrastructure.http.middlewares.logger import LoggerMiddleware
from app.infrastructure.http.middlewares.timeout import TimeoutMiddleware

MIDDLEWARES = (
    SlowAPIMiddleware,
    TimeoutMiddleware,
    LoggerMiddleware,
)


def setup_middlewares(app: FastAPI) -> None:
    for middleware in MIDDLEWARES:
        app.add_middleware(middleware)


def setup_admin_middlewares(admin_app: FastAPI) -> None:
    for middleware in MIDDLEWARES:
        admin_app.add_middleware(middleware)
