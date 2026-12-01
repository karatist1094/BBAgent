from app.common.configs.base import BaseConfig


class KeycloakConfig(BaseConfig):
    """Схема конфигурации keycloak"""

    KC_URL: str = "http://keycloak:8080"
    KC_COMPUTER_URL: str = "http://localhost:8080"
    KC_REALM: str = "realm"
    KC_CLIENT_ID: str = "client"
    KC_ADMIN_ID: str = "admin"
    KC_CLIENT_SECRET: str = ""
    KC_ADMIN_SECRET: str = ""


keycloak_config = KeycloakConfig()
