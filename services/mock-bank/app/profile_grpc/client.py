from __future__ import annotations

# pyright: reportAttributeAccessIssue=false
import asyncio
import os
from typing import Protocol

import grpc

from app.errors import BankError
from app.profile_grpc.generated import profile_identity_pb2, profile_identity_pb2_grpc
from app.profile_grpc.models import BankUser


class ProfileIdentityClient(Protocol):
    async def resolve_user(self, access_token: str, request_id: str) -> BankUser: ...
    async def ready(self, timeout_seconds: float = 1.0) -> bool: ...

    async def close(self) -> None: ...


class ProfileGrpcClient:
    def __init__(self, target: str | None = None, timeout_seconds: float = 3.0) -> None:
        self.target = target or os.getenv("PROFILE_GRPC_TARGET", "backend:50051")
        self.timeout_seconds = timeout_seconds
        self._channel = grpc.aio.insecure_channel(self.target)
        self._stub = profile_identity_pb2_grpc.ProfileIdentityStub(self._channel)

    async def resolve_user(self, access_token: str, request_id: str) -> BankUser:
        try:
            response = await self._stub.ResolveBankUser(
                profile_identity_pb2.ResolveBankUserRequest(),
                metadata=(
                    ("authorization", f"Bearer {access_token}"),
                    ("x-request-id", request_id),
                ),
                timeout=self.timeout_seconds,
            )
        except grpc.aio.AioRpcError as exc:
            if exc.code() == grpc.StatusCode.UNAUTHENTICATED:
                raise BankError(
                    401, "INVALID_ACCESS_TOKEN", "Токен отсутствует, истек или недействителен"
                ) from exc
            if exc.code() == grpc.StatusCode.PERMISSION_DENIED:
                raise BankError(
                    403, "BANK_PROFILE_FORBIDDEN", "Пользователь не привязан к банковскому клиенту"
                ) from exc
            if exc.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
                raise BankError(
                    503, "PROFILE_SERVICE_UNAVAILABLE", "Не удалось проверить профиль пользователя"
                ) from exc
            raise BankError(
                502, "PROFILE_SERVICE_ERROR", "Ошибка проверки профиля пользователя"
            ) from exc

        return BankUser(
            user_id=response.user_id,
            username=response.username,
            bank_client_id=response.bank_client_id,
            bank_user_id=response.bank_user_id,
            position_id=response.position_id,
            roles=frozenset(response.roles),
            sign_limit=response.sign_limit,
            signature_level=response.signature_level,
            can_sign=response.can_sign,
        )

    async def close(self) -> None:
        await self._channel.close()

    async def ready(self, timeout_seconds: float = 1.0) -> bool:
        try:
            await asyncio.wait_for(self._channel.channel_ready(), timeout=timeout_seconds)
        except TimeoutError:
            return False
        return True
