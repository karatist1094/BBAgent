import asyncio

from fastapi import status
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.common.configs.application import application_config
from app.common.exceptions.handler import exception_handler
from app.infrastructure.http.middlewares.exceptions import EndpointTimeoutError


class TimeoutMiddleware(BaseHTTPMiddleware):
    """Middleware контроля за зависшими запросами"""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        try:
            response = await asyncio.wait_for(
                call_next(request), application_config.APP_TIMEOUT
            )
        except asyncio.TimeoutError:
            return exception_handler(
                request,
                EndpointTimeoutError(
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    description="Endpoint gateway timeout",
                ),
            )

        return response
