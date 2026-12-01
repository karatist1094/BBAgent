from keycloak import KeycloakAdmin

from app.common.configs.keycloak import keycloak_config


def kc_send_verify_email(user_id: str, keycloak_admin: KeycloakAdmin) -> None:
    keycloak_admin.send_verify_email(user_id, keycloak_config.KC_ADMIN_ID)


def kc_send_set_password_email(user_id: str, keycloak_admin: KeycloakAdmin) -> None:
    payload = ["UPDATE_PASSWORD"]
    keycloak_admin.send_update_account(
        user_id, payload=payload, client_id=keycloak_config.KC_ADMIN_ID
    )
