from keycloak import KeycloakAdmin

from app.common.configs.keycloak import keycloak_config
from app.infrastructure.celery.tasks.schedule.utils import (
    kc_delete_disabled_accounts,
    kc_delete_unverified_accounts,
)
from app.infrastructure.celery.utils import celery_worker
from app.infrastructure.smtp.templates.delete import (
    delete_user_body,
    delete_user_subject,
)


@celery_worker.task(
    name="celery-delete-unverified-users-task",
    max_retries=3,
    default_retry_delay=60,
    time_limit=300,
    autoretry_for=(Exception,),
)
def celery_delete_unverified_users() -> None:
    keycloak_admin = KeycloakAdmin(
        server_url=keycloak_config.KC_URL,
        realm_name=keycloak_config.KC_REALM,
        client_id=keycloak_config.KC_ADMIN_ID,
        client_secret_key=keycloak_config.KC_ADMIN_SECRET,
        verify=False,
        timeout=10,
        max_retries=3,
    )

    kc_delete_unverified_accounts(keycloak_admin)


@celery_worker.task(
    name="celery-delete-disabled-users-task",
    max_retries=3,
    default_retry_delay=60,
    time_limit=300,
    autoretry_for=(Exception,),
)
def celery_delete_disabled_users() -> None:
    keycloak_admin = KeycloakAdmin(
        server_url=keycloak_config.KC_URL,
        realm_name=keycloak_config.KC_REALM,
        client_id=keycloak_config.KC_ADMIN_ID,
        client_secret_key=keycloak_config.KC_ADMIN_SECRET,
        verify=False,
        timeout=10,
        max_retries=3,
    )

    emails_list = kc_delete_disabled_accounts(keycloak_admin)
    if emails_list:
        for email in emails_list:
            celery_worker.send_task(
                "celery-send-email-task",
                args=(email, delete_user_subject(), delete_user_body()),
            )
