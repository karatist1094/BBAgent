from __future__ import annotations
# pyright: reportArgumentType=false,reportAttributeAccessIssue=false

from dataclasses import dataclass
from typing import Any

import grpc
import pytest

from app.infrastructure.grpc.generated.profile_identity_pb2 import (
    ResolveBankUserRequest,
)
from app.infrastructure.grpc.profile_identity import ProfileIdentityServicer


class FakeOpenID:
    async def a_decode_token(self, token: str) -> dict[str, Any]:
        if token != "valid-token":
            raise ValueError("invalid token")
        return {
            "sub": "keycloak-user-1",
            "preferred_username": "accountant",
            "realm_access": {"roles": ["CLIENT_USER", "CLIENT_ACCOUNTANT"]},
        }


class FakeKeycloakAdmin:
    async def a_get_user(self, user_id: str) -> dict[str, Any]:
        assert user_id == "keycloak-user-1"
        return {
            "enabled": True,
            "username": "accountant",
            "attributes": {
                "bank_client_id": ["2000000020"],
                "bank_user_id": ["30700047"],
                "position_id": ["1100000025"],
                "sign_limit": ["5000.00"],
                "signature_level": ["FIRST"],
            },
        }


@dataclass
class RpcAbort(Exception):
    status: grpc.StatusCode
    details: str


class FakeContext:
    def __init__(self, authorization: str | None) -> None:
        self.authorization = authorization

    def invocation_metadata(self) -> list[Any]:
        if self.authorization is None:
            return []
        return [
            type(
                "Metadata", (), {"key": "authorization", "value": self.authorization}
            )()
        ]

    async def abort(self, status: grpc.StatusCode, details: str) -> None:
        raise RpcAbort(status, details)


@pytest.mark.asyncio
async def test_resolve_bank_user_uses_keycloak_identity_and_bank_attributes() -> None:
    servicer = ProfileIdentityServicer(FakeOpenID(), FakeKeycloakAdmin())

    result = await servicer.ResolveBankUser(
        ResolveBankUserRequest(),
        FakeContext("Bearer valid-token"),
    )

    assert result.user_id == "keycloak-user-1"
    assert result.bank_client_id == 2000000020
    assert result.bank_user_id == 30700047
    assert result.position_id == 1100000025
    assert result.roles == ["CLIENT_USER", "CLIENT_ACCOUNTANT"]
    assert result.sign_limit == "5000.00"
    assert result.can_sign is True


@pytest.mark.asyncio
async def test_resolve_bank_user_rejects_missing_bearer_token() -> None:
    servicer = ProfileIdentityServicer(FakeOpenID(), FakeKeycloakAdmin())

    with pytest.raises(RpcAbort) as error:
        await servicer.ResolveBankUser(ResolveBankUserRequest(), FakeContext(None))

    assert error.value.status == grpc.StatusCode.UNAUTHENTICATED


@pytest.mark.asyncio
async def test_resolve_bank_user_rejects_invalid_access_token() -> None:
    servicer = ProfileIdentityServicer(FakeOpenID(), FakeKeycloakAdmin())

    with pytest.raises(RpcAbort) as error:
        await servicer.ResolveBankUser(
            ResolveBankUserRequest(),
            FakeContext("Bearer invalid-token"),
        )

    assert error.value.status == grpc.StatusCode.UNAUTHENTICATED
