from app.common.configs.base import BaseConfig


class BrokerConfig(BaseConfig):
    """Схема конфигурации брокера сообщений"""

    RABBITMQ_USER: str = "admin"
    RABBITMQ_PASSWORD: str = ""
    RABBITMQ_HOST: str = "rabbitmq"
    RABBITMQ_PORT: int = 5672


broker_config = BrokerConfig()
