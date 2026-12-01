import pytest
from fastapi import status


class TestAdminUserRouters:
    """Интеграционные тесты административных REST-ручек."""

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_assign_and_remove_role(
        self,
        client,
        admin_headers,
        fake_keycloak,
        celery_send_task,
    ):
        response = await client.post(
            "/admin/api/v1/users/user-id/roles",
            headers=admin_headers,
            json={"role": "standard"},
        )

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert "standard" in fake_keycloak.users["user-id"]["realmRoles"]

        response = await client.request(
            "DELETE",
            "/admin/api/v1/users/user-id/roles",
            headers=admin_headers,
            json={"role": "standard"},
        )

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert "standard" not in fake_keycloak.users["user-id"]["realmRoles"]
        assert celery_send_task.call_count == 2

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_admin_role_cannot_be_removed(
        self,
        client,
        admin_headers,
    ):
        response = await client.request(
            "DELETE",
            "/admin/api/v1/users/user-id/roles",
            headers=admin_headers,
            json={"role": "admin"},
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert response.json()["title"] == "RemoveRoleError"

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_delete_user(
        self,
        client,
        admin_headers,
        fake_keycloak,
    ):
        response = await client.delete(
            "/admin/api/v1/users/user-id",
            headers=admin_headers,
        )

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert "user-id" not in fake_keycloak.users

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_admin_endpoint_requires_admin_role(
        self,
        client,
        user_headers,
    ):
        response = await client.delete(
            "/admin/api/v1/users/user-id",
            headers=user_headers,
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN
