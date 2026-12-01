from urllib.parse import urlencode

from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse

from app.common.configs.application import application_config
from app.common.configs.keycloak import keycloak_config
from app.common.limiting.limiter import limiter

auth_router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@auth_router.get(
    "/logout",
    summary="Logout",
    description="Ручка выхода из аккаунта",
    include_in_schema=False,
)
@auth_router.post(
    "/logout",
    summary="Logout",
    description="Ручка выхода из аккаунта",
    include_in_schema=False,
)
@limiter.limit("10/minute")
def logout_endpoint(request: Request, response: Response) -> RedirectResponse:
    query = {
        "client_id": keycloak_config.KC_CLIENT_ID,
        "post_logout_redirect_uri": application_config.POST_LOGOUT_REDIRECT_URI,
    }
    return RedirectResponse(
        f"{keycloak_config.KC_COMPUTER_URL}/realms/{keycloak_config.KC_REALM}/protocol/openid-connect/logout?{urlencode(query)}"
    )
