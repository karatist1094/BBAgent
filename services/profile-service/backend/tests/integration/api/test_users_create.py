import pytest
from fastapi import status

from app.common.dtos.users.dtos import CreateUserInfoDTO


class TestCreateUserRouter:
    """Интеграционные тесты POST /api/v1/users/create."""

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_create_user(
        self,
        client,
        fake_keycloak,
        celery_send_task,
    ):
        response = await client.post(
            "/api/v1/users/create",
            json={
                "username": "new-user",
                "email": "new-user@example.com",
                "password": "secret",
                "firstName": "Ivan",
                "lastName": "Ivanov",
            },
        )

        assert response.status_code == status.HTTP_201_CREATED
        response_data = response.json()
        assert response_data.keys() == CreateUserInfoDTO.model_fields.keys()

        user_id = response_data["user_id"]
        assert user_id in fake_keycloak.users
        assert fake_keycloak.users[user_id]["username"] == "new-user"
        assert fake_keycloak.users[user_id]["email"] == "new-user@example.com"

        celery_send_task.assert_called_once()
        assert celery_send_task.call_args.args[0] == ("celery-send-verify-email-task")

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_create_user_without_optional_names(
        self,
        client,
        fake_keycloak,
    ):
        response = await client.post(
            "/api/v1/users/create",
            json={
                "username": "minimal-user",
                "email": "minimal@example.com",
                "password": "secret",
            },
        )

        assert response.status_code == status.HTTP_201_CREATED
        user = fake_keycloak.users[response.json()["user_id"]]
        assert user["firstName"] is None
        assert user["lastName"] is None
