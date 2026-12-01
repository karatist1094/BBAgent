from app.common.configs.base import BaseConfig


class ApplicationConfig(BaseConfig):
    """Конфигурация настроек приложения"""

    ENVIRONMENT: str = "dev"
    PROJECT_NAME_STR: str = "Project"
    PROJECT_NAME: str = "project"
    PROJECT_VERSION: str = "0.0.0"
    APP_TIMEOUT: int = 15

    @property
    def is_test(self) -> bool:
        return self.ENVIRONMENT == "test"


application_config = ApplicationConfig()
