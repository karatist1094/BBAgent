from app.common.configs.base import BaseConfig


class ApplicationConfig(BaseConfig):
    """Конфигурация настроек приложения"""

    ENVIRONMENT: str = "dev"
    PROJECT_AUTHOR: str = "author"
    PROJECT_NAME_STR: str = "Project"
    PROJECT_NAME: str = "project"
    PROJECT_VERSION: str = "0.0.0"
    APP_SERVER_PORT: int = 8000
    APP_TIMEOUT: int = 15

    @property
    def is_test(self) -> bool:
        return self.ENVIRONMENT == "test"

    @property
    def is_prod(self) -> bool:
        return self.ENVIRONMENT == "prod"

    @property
    def is_dev(self) -> bool:
        return self.ENVIRONMENT == "dev"


application_config = ApplicationConfig()
