from pydantic import Field

from app.common.dtos.base import BaseDTO


class UserContext(BaseDTO):
    """Модель для сборки context из UserContext"""

    user_id: str | None = None
    username: str | None = None
    roles: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)


class RequestContext(BaseDTO):
    """Модель для сборки context из RequestContext"""

    request_id: str
