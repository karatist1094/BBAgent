from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.errors import BankError
from app.profile_grpc.client import ProfileGrpcClient
from app.profile_grpc.models import BankUser

bearer_scheme = HTTPBearer(
    scheme_name="KeycloakBearer",
    bearerFormat="JWT",
    description="Access token валидируется через profile-service по gRPC.",
    auto_error=False,
)
BANK_USER_ROLES = frozenset({"CLIENT_USER", "CLIENT_ACCOUNTANT", "CLIENT_ADMIN", "AI_AGENT"})


async def resolve_bank_user(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Security(bearer_scheme),
    ],
) -> BankUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise BankError(401, "AUTHENTICATION_REQUIRED", "Требуется Bearer access token")
    client: ProfileGrpcClient = request.app.state.profile_identity_client
    user = await client.resolve_user(credentials.credentials, request.state.request_id)
    request.state.bank_user = user
    return user


async def require_bank_user(
    user: Annotated[BankUser, Depends(resolve_bank_user)],
) -> BankUser:
    if user.bank_client_id <= 0:
        raise BankError(403, "BANK_CLIENT_REQUIRED", "Профиль не связан с банковским клиентом")
    if not BANK_USER_ROLES.intersection(user.roles):
        raise BankError(403, "BANK_ROLE_REQUIRED", "Нет банковской роли клиента")
    return user


async def require_bank_admin(
    user: Annotated[BankUser, Depends(resolve_bank_user)],
) -> BankUser:
    if not ({"admin", "BANK_ADMIN"} & user.roles):
        raise BankError(403, "ADMIN_ROLE_REQUIRED", "Требуется банковская роль администратора")
    return user


def current_bank_user(request: Request) -> BankUser:
    user = getattr(request.state, "bank_user", None)
    if user is None:
        raise BankError(401, "BANK_USER_CONTEXT_MISSING", "Профиль пользователя не загружен")
    return user
