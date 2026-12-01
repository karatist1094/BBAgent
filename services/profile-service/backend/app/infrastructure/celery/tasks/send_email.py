from keycloak import KeycloakAdmin

from app.common.configs.keycloak import keycloak_config
from app.infrastructure.celery.utils import celery_worker
from app.infrastructure.keycloak.email_sender.utils import (
    kc_send_set_password_email,
    kc_send_verify_email,
)
from app.infrastructure.smtp.utils import send_email


@celery_worker.task(
    name="celery-send-email-task",
    max_retries=3,
    default_retry_delay=60,
    time_limit=300,
    autoretry_for=(Exception,),
)
def celery_send_email(to_email: str, subject: str, body: str) -> None:
    send_email(to_email, subject, body)


@celery_worker.task(
    name="celery-send-verify-email-task",
    max_retries=3,
    default_retry_delay=60,
    time_limit=300,
    autoretry_for=(Exception,),
)
def celery_send_verify_email(user_id: str) -> None:
    keycloak_admin = KeycloakAdmin(
        server_url=keycloak_config.KC_URL,
        realm_name=keycloak_config.KC_REALM,
        client_id=keycloak_config.KC_ADMIN_ID,
        client_secret_key=keycloak_config.KC_ADMIN_SECRET,
        verify=False,
        timeout=10,
        max_retries=3,
    )
    kc_send_verify_email(user_id, keycloak_admin)


@celery_worker.task(
    name="celery-send-set-password-email-task",
    max_retries=3,
    default_retry_delay=60,
    time_limit=300,
    autoretry_for=(Exception,),
)
def celery_send_set_password_email(user_id: str) -> None:
    keycloak_admin = KeycloakAdmin(
        server_url=keycloak_config.KC_URL,
        realm_name=keycloak_config.KC_REALM,
        client_id=keycloak_config.KC_ADMIN_ID,
        client_secret_key=keycloak_config.KC_ADMIN_SECRET,
        verify=False,
        timeout=10,
        max_retries=3,
    )
    kc_send_set_password_email(user_id, keycloak_admin)
