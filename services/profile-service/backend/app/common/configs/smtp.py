from app.common.configs.base import BaseConfig


class SMTPConfig(BaseConfig):
    """Схема конфигурации SMTP клиента"""

    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_TIMEOUT: int = 30


smtp_config = SMTPConfig()
