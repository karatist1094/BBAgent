import pytest
from fastapi import status


class TestCeleryAdminApps:
    """Интеграционные тесты смонтированных Celery-интерфейсов."""

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_celery_tasks_with_admin_token(
        self,
        client,
        admin_headers,
    ):
        response = await client.get(
            "/admin/celery/tasks",
            headers=admin_headers,
        )

        assert response.status_code == status.HTTP_200_OK
        task_names = {task["name"] for task in response.json()}
        assert {
            "celery-send-email-task",
            "celery-send-set-password-email-task",
            "celery-delete-disabled-users-task",
        } <= task_names
        assert "celery-send-verify-email-task" not in task_names

    @pytest.mark.integration
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "headers",
        [{}, {"Authorization": "Bearer bad"}],
    )
    async def test_celery_tasks_requires_admin(self, client, headers):
        response = await client.get(
            "/admin/celery/tasks",
            headers=headers,
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_celery_beat_schedule_with_admin_token(
        self,
        client,
        admin_headers,
    ):
        response = await client.get(
            "/admin/celery-beat/schedule",
            headers=admin_headers,
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()
