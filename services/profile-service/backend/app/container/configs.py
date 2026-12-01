from dishka import Provider, Scope, provide
from keycloak import KeycloakAdmin, KeycloakOpenID
from redis.asyncio import Redis

from app.common.configs.keycloak import keycloak_config
from app.common.configs.redis import redis_config


class KeycloakProvider(Provider):
    """Провайдер по созданию keycloak"""

    @provide(scope=Scope.APP)
    def build_keycloak_openid(self) -> KeycloakOpenID:
        return KeycloakOpenID(
            keycloak_config.KC_URL,
            keycloak_config.KC_REALM,
            keycloak_config.KC_CLIENT_ID,
            keycloak_config.KC_CLIENT_SECRET,
            verify=keycloak_config.KC_VERIFY_SSL,
            timeout=10,
            max_retries=3,
        )

    @provide(scope=Scope.APP)
    def build_keycloak_admin(self) -> KeycloakAdmin:
        return KeycloakAdmin(
            server_url=keycloak_config.KC_URL,
            realm_name=keycloak_config.KC_REALM,
            client_id=keycloak_config.KC_ADMIN_ID,
            client_secret_key=keycloak_config.KC_ADMIN_SECRET,
            verify=keycloak_config.KC_VERIFY_SSL,
            timeout=10,
            max_retries=3,
        )


class RedisProvider(Provider):
    """Провайдер по созданию клиента Redis"""

    @provide(scope=Scope.APP)
    def build_redis_cli(self) -> Redis:
        return Redis(
            host=redis_config.REDIS_HOST,
            port=redis_config.REDIS_PORT,
            db=redis_config.REDIS_APP_DB,
            password=redis_config.REDIS_PASS or None,
            socket_timeout=3,
            socket_connect_timeout=5,
            decode_responses=True,
        )
