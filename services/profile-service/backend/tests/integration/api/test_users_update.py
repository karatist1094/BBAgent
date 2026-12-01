import pytest
from fastapi import status


class TestUpdateMeRouter:
    """Интеграционные тесты PUT /api/v1/users/me."""

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_update_me_only_first_name(
        self,
        client,
        fake_keycloak,
        user_headers,
    ):
        response = await client.put(
            "/api/v1/users/me",
            headers=user_headers,
            json={"firstName": "Petr"},
        )

        assert response.status_code == status.HTTP_204_NO_CONTENT
        user = fake_keycloak.users["user-id"]
        assert user["firstName"] == "Petr"
        assert user["username"] == "user"
        assert user["email"] == "user@example.com"

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_update_me_changes_email_without_verification(
        self,
        client,
        fake_keycloak,
        user_headers,
    ):
        response = await client.put(
            "/api/v1/users/me",
            headers=user_headers,
            json={"email": "new-user@example.com"},
        )

        assert response.status_code == status.HTTP_204_NO_CONTENT
        user = fake_keycloak.users["user-id"]
        assert user["email"] == "new-user@example.com"
        assert user["emailVerified"] is True
        assert "email_set_at" not in user["attributes"]

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_update_me_without_token(self, client):
        response = await client.put(
            "/api/v1/users/me",
            json={"firstName": "Petr"},
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
