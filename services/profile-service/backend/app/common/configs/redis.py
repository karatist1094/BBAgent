from app.common.configs.base import BaseConfig


class RedisConfig(BaseConfig):
    """Схема конфигурации Redis"""

    REDIS_PASS: str = ""
    REDIS_HOST: str = "redis"
    REDIS_PORT: int = 6379
    REDIS_APP_DB: int = 0
    REDIS_RATE_DB: int = 1
    REDIS_QUEUE_DB: int = 2

    def _url(self, db_name: int) -> str:
        return (
            f"redis://:{self.REDIS_PASS}@{self.REDIS_HOST}:{self.REDIS_PORT}/{db_name}"
        )

    @property
    def app_db_url(self) -> str:
        return self._url(self.REDIS_APP_DB)

    @property
    def rate_db_url(self) -> str:
        return self._url(self.REDIS_RATE_DB)

    @property
    def queue_db_url(self) -> str:
        return self._url(self.REDIS_QUEUE_DB)


redis_config = RedisConfig()
