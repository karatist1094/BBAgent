from app.common.dtos.base import BaseDTO


class UserContext(BaseDTO):
    """Модель для сборки context из UserContext"""

    user_id: str | None = None
    username: str | None = None


class RequestContext(BaseDTO):
    """Модель для сборки context из RequestContext"""

    request_id: str
