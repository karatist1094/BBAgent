import pytest

from app.common.dtos.users.dtos import AdminFullUserInfoDTO


def _user(
    user_id: str,
    *,
    enabled: bool = True,
    email_verified: bool = True,
) -> AdminFullUserInfoDTO:
    return AdminFullUserInfoDTO(
        id=user_id,
        username=user_id,
        email=f"{user_id}@example.com",
        emailVerified=email_verified,
        enabled=enabled,
    )


class TestShowMeCase:
    """Тесты кейса текущего пользователя."""

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_show_me_passes_access_token(
        self,
        mock_show_current_port,
        show_me_case,
        full_user_dto,
    ):
        mock_show_current_port.execute.return_value = full_user_dto

        result = await show_me_case.execute("access-token")

        assert result == full_user_dto
        mock_show_current_port.execute.assert_awaited_once_with("access-token")


class TestShowUsersCases:
    """Тесты кейсов чтения списков пользователей."""

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_show_users_builds_pagination_query(
        self,
        mock_show_users_port,
        show_users_case,
    ):
        mock_show_users_port.execute.return_value = [_user("user-id")]

        result = await show_users_case.execute(offset=10, limit=20)

        assert result == [_user("user-id")]
        mock_show_users_port.execute.assert_awaited_once_with({"first": 10, "max": 20})

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_show_active_users_filters(
        self,
        mock_show_active_users_port,
        show_active_users_case,
    ):
        mock_show_active_users_port.execute.return_value = [_user("user-id")]

        await show_active_users_case.execute(offset=0, limit=5)

        mock_show_active_users_port.execute.assert_awaited_once_with(
            {
                "first": 0,
                "max": 5,
                "enabled": "true",
                "emailVerified": "true",
            }
        )

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_show_inactive_users_filters_and_slices(
        self,
        mock_show_users_port,
        show_inactive_users_case,
    ):
        mock_show_users_port.execute.return_value = [
            _user("active"),
            _user("disabled", enabled=False),
            _user("unverified", email_verified=False),
        ]

        result = await show_inactive_users_case.execute(offset=0, limit=10)

        assert [user.id for user in result] == ["disabled", "unverified"]

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_show_users_count(
        self,
        mock_show_users_count_port,
        show_users_count_case,
    ):
        mock_show_users_count_port.execute.return_value = 42

        assert await show_users_count_case.execute() == 42

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_show_active_users_count(
        self,
        mock_show_active_users_count_port,
        show_active_users_count_case,
    ):
        mock_show_active_users_count_port.execute.return_value = 7

        assert await show_active_users_count_case.execute() == 7
        mock_show_active_users_count_port.execute.assert_awaited_once_with(
            {"enabled": "true", "emailVerified": "true"}
        )

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_show_inactive_users_count(
        self,
        mock_show_users_count_port,
        mock_show_active_users_count_port,
        show_inactive_users_count_case,
    ):
        mock_show_users_count_port.execute.return_value = 10
        mock_show_active_users_count_port.execute.return_value = 7

        assert await show_inactive_users_count_case.execute() == 3
