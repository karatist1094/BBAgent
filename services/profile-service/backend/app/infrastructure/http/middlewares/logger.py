from time import perf_counter
from uuid import uuid4

from loguru import logger
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.common.dtos.context import RequestContext, UserContext


class LoggerMiddleware(BaseHTTPMiddleware):
    """Middleware логирования HTTP ответов"""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        rc = RequestContext(request_id=str(uuid4()))
        request.state.request_context = rc
        start_time = perf_counter()

        response = await call_next(request)

        process_time = (perf_counter() - start_time) * 1000
        process_time_str = f"{process_time:.2f} ms"

        response.headers["X-Request-ID"] = rc.request_id
        response.headers["X-Process-Time"] = process_time_str

        if not request.url.path.startswith("/api/v1"):
            return response

        user_context: UserContext | None = getattr(request.state, "user_context", None)
        user_id = "unknown"
        username = ""
        if user_context and user_context.user_id:
            user_id = user_context.user_id
            if user_context.username:
                username = user_context.username

        log_srt = f"{rc.request_id} | user:{user_id}({username}) | {request.method} {request.url.path} {response.status_code} | {process_time_str}"

        if 200 <= response.status_code < 300:
            logger.info(log_srt)
        elif 400 <= response.status_code < 500:
            logger.warning(log_srt)
        elif 500 <= response.status_code < 600:
            logger.error(log_srt)

        return response
