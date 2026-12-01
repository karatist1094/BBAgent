from enum import StrEnum


class RolesEnum(StrEnum):
    """Enum класс перечисления ролей пользователей"""

    FREE = "free"
    STANDARD = "standard"
    ULTIMA = "ultima"
    ADMIN = "admin"
