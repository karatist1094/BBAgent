from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Depends, Request, Response

from app.common.dtos.context import UserContext
from app.common.dtos.users.dtos import FullUserInfoDTO
from app.common.limiting.limiter import limiter
from app.infrastructure.security.current import get_token
from app.modules.users.service.cases.show import ShowMeCase

show_users_router = APIRouter(prefix="/api/v1/users", tags=["show-users"])


@show_users_router.get(
    "/me",
    response_model=FullUserInfoDTO,
    summary="Show me",
    description="Ручка показа собственных данных",
)
@limiter.limit("50/minute")
@inject
async def show_me_endpoint(
    request: Request,
    response: Response,
    case: FromDishka[ShowMeCase],
    access_token: str = Depends(get_token),
) -> FullUserInfoDTO:
    result = await case.execute(access_token)

    request.state.user_context = UserContext(
        user_id=result.sub, username=result.preferred_username
    )

    return result
