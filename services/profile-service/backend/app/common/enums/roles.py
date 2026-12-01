from enum import StrEnum


class RolesEnum(StrEnum):
    """Enum класс перечисления ролей пользователей"""

    FREE = "free"
    STANDARD = "standard"
    ULTIMA = "ultima"
    ADMIN = "admin"
    CLIENT_USER = "CLIENT_USER"
    CLIENT_ACCOUNTANT = "CLIENT_ACCOUNTANT"
    CLIENT_ADMIN = "CLIENT_ADMIN"
    BANK_ADMIN = "BANK_ADMIN"
    AI_AGENT = "AI_AGENT"
