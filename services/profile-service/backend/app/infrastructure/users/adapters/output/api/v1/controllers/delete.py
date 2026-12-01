from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Request, Response, status

from app.common.limiting.limiter import limiter
from app.infrastructure.celery.utils import celery_worker
from app.infrastructure.smtp.templates.delete import (
    delete_user_body,
    delete_user_subject,
)
from app.infrastructure.smtp.templates.remove_role import (
    remove_role_body,
    remove_role_subject,
)
from app.infrastructure.users.adapters.output.api.schemas import RemoveRealmRoleSchema
from app.modules.users.service.cases.delete import DeleteUserCase, RemoveRealmRoleCase

admin_delete_users_router = APIRouter(
    prefix="/api/v1/users", tags=["delete-admin-users"]
)


@admin_delete_users_router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete user by id",
    description="Ручка удаления пользователей по их id",
)
@limiter.limit("20/minute")
@inject
async def delete_user_by_id_endpoint(
    request: Request, response: Response, case: FromDishka[DeleteUserCase], user_id: str
) -> None:
    email = await case.execute(user_id)

    if email is not None:
        celery_worker.send_task(
            "celery-send-email-task",
            args=(email, delete_user_subject(), delete_user_body()),
        )


@admin_delete_users_router.delete(
    "/{user_id}/roles",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove realm role",
    description="Ручка удаления realm ролей пользователй",
)
@limiter.limit("10/minute")
@inject
async def remove_realm_role_endpoint(
    request: Request,
    response: Response,
    case: FromDishka[RemoveRealmRoleCase],
    user_id: str,
    schema: RemoveRealmRoleSchema,
) -> None:
    email = await case.execute(user_id, schema.role)

    if email is not None:
        celery_worker.send_task(
            "celery-send-email-task",
            args=(
                email,
                remove_role_subject(schema.role),
                remove_role_body(schema.role),
            ),
        )
