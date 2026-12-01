import time

from fastapi import status
from keycloak import KeycloakAdmin, KeycloakDeleteError, KeycloakGetError

from app.common.decorators.exception import kcerrorfunc_sync
from app.infrastructure.celery.tasks.schedule.dtos import InactiveUserInfoDTO
from app.infrastructure.celery.tasks.schedule.exceptions import CleanupError


@kcerrorfunc_sync
def _kc_delete(
    keycloak_admin: KeycloakAdmin,
    query: dict,
    max_time: int,
    *,
    unverified: bool = False,
    disabled: bool = False,
) -> list[str]:
    try:
        users = keycloak_admin.get_users(query)

    except KeycloakGetError as exc:
        raise CleanupError(
            description="Failed to fetch users",
            status_code=status.HTTP_404_NOT_FOUND,
        ) from exc

    users_dto = [InactiveUserInfoDTO.model_validate(user) for user in users]

    deleted_emails_list = []
    now = int(time.time())

    for user in users_dto:
        if user.attributes is None:
            continue

        diff = 0

        if unverified and user.attributes.email_set_at:
            email_set_at = int(user.attributes.email_set_at[0])
            diff = now - email_set_at

        elif disabled and user.attributes.account_closed_at:
            account_closed_at = int(user.attributes.account_closed_at[0])
            diff = now - account_closed_at

        if diff > max_time:
            if user.email is not None:
                deleted_emails_list.append(user.email)

            try:
                keycloak_admin.delete_user(user.id)

            except KeycloakDeleteError as exc:
                raise CleanupError(
                    description=f"Failed to delete user {user.id}",
                    status_code=status.HTTP_404_NOT_FOUND,
                ) from exc

    return deleted_emails_list


def kc_delete_unverified_accounts(keycloak_admin: KeycloakAdmin) -> None:
    """Функция удаления неверифицированных в течение 24 часов пользователей"""

    query = {"emailVerified": "false"}
    max_time = 60 * 60 * 24

    _kc_delete(keycloak_admin, query, max_time, unverified=True)


def kc_delete_disabled_accounts(keycloak_admin: KeycloakAdmin) -> list[str]:
    """Функция удаления закрытых в течение 15 дней аккаунтов"""

    query = {"enabled": "false"}
    max_time = 60 * 60 * 24 * 15

    return _kc_delete(keycloak_admin, query, max_time, disabled=True)
