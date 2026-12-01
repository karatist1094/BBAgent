from fastapi.requests import Request

from app.common.dtos.context import UserContext


def get_remote_user(request: Request) -> str:
    """
    Returns the user or ip address for the current request (or 127.0.0.1 if none found)
    """
    user_context: UserContext | None = getattr(request.state, "user_context", None)
    if user_context and user_context.user_id:
        return f"user:{user_context.user_id}"

    if not request.client or not request.client.host:
        return "ip:127.0.0.1"

    return f"ip:{request.client.host}"
