import copy

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Request, Response, status

from app.common.limiting.limiter import limiter
from app.infrastructure.celery.utils import celery_worker
from app.infrastructure.security.current import CurrentUser
from app.infrastructure.smtp.templates.close import close_user_body, close_user_subject
from app.infrastructure.smtp.templates.restore import (
    restore_user_body,
    restore_user_subject,
)
from app.infrastructure.users.adapters.output.api.schemas import (
    RestoreMeSchema,
    SetPasswordSchema,
    UpdateMeSchema,
)
from app.modules.users.service.cases.update import (
    CloseMeCase,
    RestoreMeCase,
    SetPasswordCase,
    UpdateMeCase,
)

update_users_router = APIRouter(prefix="/api/v1/users", tags=["update-users"])


@update_users_router.put(
    "/close/me",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Close me",
    description="Ручка закрытия собственного аккаунта",
)
@limiter.limit("7/minute")
@inject
async def close_me_endpoint(
    request: Request,
    response: Response,
    case: FromDishka[CloseMeCase],
    current_user: CurrentUser,
) -> None:
    email = await case.execute(current_user.sub)

    if email is not None:
        celery_worker.send_task(
            "celery-send-email-task",
            args=(email, close_user_subject(), close_user_body()),
        )


@update_users_router.put(
    "/restore/me",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Restore me by creds",
    description="Ручка восстановления собственного аккаунта по creds",
)
@limiter.limit("7/minute")
@inject
async def restore_me_by_creds_endpoint(
    request: Request,
    response: Response,
    case: FromDishka[RestoreMeCase],
    schema: RestoreMeSchema,
) -> None:
    email = await case.execute(**schema.model_dump())

    if email is not None:
        celery_worker.send_task(
            "celery-send-email-task",
            args=(email, restore_user_subject(), restore_user_body()),
        )


@update_users_router.put(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Update me",
    description="Ручка обновления данных собственного аккаунта",
)
@limiter.limit("10/minute")
@inject
async def update_me_endpoint(
    request: Request,
    response: Response,
    case: FromDishka[UpdateMeCase],
    schema: UpdateMeSchema,
    current_user: CurrentUser,
) -> None:
    copy_schema = copy.deepcopy(schema.model_dump(exclude_none=True))

    await case.execute(current_user.sub, schema.model_dump(exclude_none=True))

    if copy_schema.get("email"):
        celery_worker.send_task(
            "celery-send-verify-email-task", args=(current_user.sub,)
        )


@update_users_router.patch(
    "/set-password",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Set password by email",
    description="Ручка смены пароля по email через письмо",
)
@limiter.limit("5/minute")
@inject
async def set_password_by_email_endpoint(
    request: Request,
    response: Response,
    case: FromDishka[SetPasswordCase],
    schema: SetPasswordSchema,
) -> None:
    result = await case.execute(schema.email)

    celery_worker.send_task("celery-send-set-password-email-task", args=(result,))
