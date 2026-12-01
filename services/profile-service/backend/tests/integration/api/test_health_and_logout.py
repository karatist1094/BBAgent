import pytest
from fastapi import status


class TestHealthAndLogout:
    """Интеграционные тесты health и logout."""

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_health(self, client):
        response = await client.get("/health")

        assert response.status_code == status.HTTP_200_OK
        assert response.json() == {
            "service": "application",
            "status": "health",
        }

    @pytest.mark.integration
    @pytest.mark.asyncio
    @pytest.mark.parametrize("method", ["GET", "POST"])
    async def test_logout_redirects_to_keycloak(self, client, method):
        response = await client.request(
            method,
            "/api/v1/auth/logout",
            follow_redirects=False,
        )

        assert response.status_code == status.HTTP_307_TEMPORARY_REDIRECT
        assert "/protocol/openid-connect/logout" in response.headers["location"]
        assert "client_id=" in response.headers["location"]
