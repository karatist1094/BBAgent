from app.common.dtos.base import BaseDTO


class RealmAccessDTO(BaseDTO):
    """DTO для передачи ролей"""

    roles: list[str]


class TokenInfoDTO(BaseDTO):
    """DTO для передачи информации из access токена"""

    sub: str
    preferred_username: str | None = None
    given_name: str | None = None
    realm_access: RealmAccessDTO
