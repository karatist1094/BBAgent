import pytest
from fastapi import status


class TestAdminGraphQL:
    """Интеграционные тесты GraphQL-схемы администратора."""

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_introspection_without_token(self, client):
        response = await client.post(
            "/admin/api/graphql",
            json={"query": "{ __schema { queryType { name } } }"},
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["data"]["__schema"]["queryType"]["name"] == ("UserQuery")

    @pytest.mark.integration
    @pytest.mark.asyncio
    @pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer bad"}])
    async def test_get_users_requires_admin(self, client, headers):
        response = await client.post(
            "/admin/api/graphql",
            headers=headers,
            json={"query": "{ getUsers { totalCount } }"},
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["data"] is None
        assert response.json()["errors"][0]["message"] == (
            "Admin authorization required"
        )

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_get_users_with_admin_token(self, client, admin_headers):
        response = await client.post(
            "/admin/api/graphql",
            headers=admin_headers,
            json={
                "query": (
                    "{ getUsers(limit: 10) { totalCount users { id username } } }"
                )
            },
        )

        assert response.status_code == status.HTTP_200_OK
        data = response.json()["data"]["getUsers"]
        assert data["totalCount"] == 3
        assert {user["id"] for user in data["users"]} == {
            "admin-id",
            "user-id",
            "closed-id",
        }

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_get_user_with_admin_token(self, client, admin_headers):
        response = await client.post(
            "/admin/api/graphql",
            headers=admin_headers,
            json={
                "query": (
                    "query($id: String!) { getUser(userId: $id) { id username email } }"
                ),
                "variables": {"id": "user-id"},
            },
        )

        assert response.status_code == status.HTTP_200_OK
        user = response.json()["data"]["getUser"]
        assert user == {
            "id": "user-id",
            "username": "user",
            "email": "user@example.com",
        }
