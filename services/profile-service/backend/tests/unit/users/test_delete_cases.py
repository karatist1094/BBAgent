import pytest

from app.common.enums.roles import RolesEnum
from app.common.exceptions.users.exceptions import RemoveRoleError


class TestDeleteUserCase:
    """Тесты удаления пользователя."""

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_delete_user_returns_email(
        self,
        mock_delete_user_port,
        delete_user_case,
    ):
        mock_delete_user_port.execute.return_value = "user@example.com"

        result = await delete_user_case.execute("user-id")

        assert result == "user@example.com"
        mock_delete_user_port.execute.assert_awaited_once_with("user-id")


class TestRemoveRealmRoleCase:
    """Тесты снятия realm-роли."""

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_remove_role_forbidden_for_admin(
        self,
        mock_remove_role_port,
        remove_role_case,
    ):
        with pytest.raises(RemoveRoleError) as exc_info:
            await remove_role_case.execute("user-id", RolesEnum.ADMIN)

        assert exc_info.value.status_code == 403
        mock_remove_role_port.execute.assert_not_awaited()

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_remove_role_delegates_to_port(
        self,
        mock_remove_role_port,
        remove_role_case,
    ):
        mock_remove_role_port.execute.return_value = "user@example.com"

        result = await remove_role_case.execute("user-id", RolesEnum.FREE)

        assert result == "user@example.com"
        mock_remove_role_port.execute.assert_awaited_once_with(
            "user-id", RolesEnum.FREE
        )
