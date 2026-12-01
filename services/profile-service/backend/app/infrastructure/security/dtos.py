from pydantic import Field

from app.common.dtos.base import BaseDTO


class RealmAccessDTO(BaseDTO):
    """DTO для передачи ролей"""

    roles: list[str] = Field(default_factory=list)


class TokenInfoDTO(BaseDTO):
    """DTO для передачи информации из access токена"""

    sub: str
    preferred_username: str | None = None
    realm_access: RealmAccessDTO = Field(default_factory=RealmAccessDTO)
