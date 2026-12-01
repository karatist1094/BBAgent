from unittest.mock import AsyncMock

import pytest

from app.common.dtos.users.dtos import AdminFullUserInfoDTO, FullUserInfoDTO
from app.modules.users.ports.create import AssignUserRolePort, CreateUserPort
from app.modules.users.ports.delete import DeleteUserPort, RemoveRolePort
from app.modules.users.ports.show import (
    ShowActiveUsersCountPort,
    ShowActiveUsersPort,
    ShowCurrentPort,
    ShowRowUserPort,
    ShowRowUsersPort,
    ShowUserPort,
    ShowUsersCountPort,
    ShowUsersPort,
)
from app.modules.users.ports.update import (
    CloseCurrentPort,
    RestoreCurrentPort,
    UpdateCurrentPort,
)
from app.modules.users.service.cases.create import (
    AssignRealmRoleCase,
    CreateUserCase,
)
from app.modules.users.service.cases.delete import (
    DeleteUserCase,
    RemoveRealmRoleCase,
)
from app.modules.users.service.cases.show import (
    ShowActiveUsersCase,
    ShowActiveUsersCountCase,
    ShowInactiveUsersCase,
    ShowInactiveUsersCountCase,
    ShowMeCase,
    ShowUserCase,
    ShowUsersCase,
    ShowUsersCountCase,
)
from app.modules.users.service.cases.update import (
    CloseMeCase,
    RestoreMeCase,
    SetPasswordCase,
    UpdateMeCase,
)


@pytest.fixture
def user_row() -> dict:
    return {
        "id": "user-id",
        "username": "user",
        "email": "user@example.com",
        "emailVerified": True,
        "enabled": True,
        "firstName": "Ivan",
        "lastName": "Ivanov",
        "attributes": {},
    }


@pytest.fixture
def admin_user_dto() -> AdminFullUserInfoDTO:
    return AdminFullUserInfoDTO(
        id="user-id",
        username="user",
        email="user@example.com",
        emailVerified=True,
        enabled=True,
        firstName="Ivan",
        lastName="Ivanov",
    )


@pytest.fixture
def full_user_dto() -> FullUserInfoDTO:
    return FullUserInfoDTO(
        sub="user-id",
        email_verified=True,
        preferred_username="user",
        email="user@example.com",
        name="Ivan Ivanov",
        given_name="Ivan",
        family_name="Ivanov",
    )


@pytest.fixture
def mock_create_user_port() -> AsyncMock:
    return AsyncMock(spec=CreateUserPort)


@pytest.fixture
def mock_assign_role_port() -> AsyncMock:
    return AsyncMock(spec=AssignUserRolePort)


@pytest.fixture
def mock_show_current_port() -> AsyncMock:
    return AsyncMock(spec=ShowCurrentPort)


@pytest.fixture
def mock_show_user_port() -> AsyncMock:
    return AsyncMock(spec=ShowUserPort)


@pytest.fixture
def mock_show_row_user_port() -> AsyncMock:
    return AsyncMock(spec=ShowRowUserPort)


@pytest.fixture
def mock_show_users_port() -> AsyncMock:
    return AsyncMock(spec=ShowUsersPort)


@pytest.fixture
def mock_show_row_users_port() -> AsyncMock:
    return AsyncMock(spec=ShowRowUsersPort)


@pytest.fixture
def mock_show_active_users_port() -> AsyncMock:
    return AsyncMock(spec=ShowActiveUsersPort)


@pytest.fixture
def mock_show_users_count_port() -> AsyncMock:
    return AsyncMock(spec=ShowUsersCountPort)


@pytest.fixture
def mock_show_active_users_count_port() -> AsyncMock:
    return AsyncMock(spec=ShowActiveUsersCountPort)


@pytest.fixture
def mock_close_current_port() -> AsyncMock:
    return AsyncMock(spec=CloseCurrentPort)


@pytest.fixture
def mock_restore_current_port() -> AsyncMock:
    return AsyncMock(spec=RestoreCurrentPort)


@pytest.fixture
def mock_update_current_port() -> AsyncMock:
    return AsyncMock(spec=UpdateCurrentPort)


@pytest.fixture
def mock_delete_user_port() -> AsyncMock:
    return AsyncMock(spec=DeleteUserPort)


@pytest.fixture
def mock_remove_role_port() -> AsyncMock:
    return AsyncMock(spec=RemoveRolePort)


@pytest.fixture
def create_user_case(mock_create_user_port) -> CreateUserCase:
    return CreateUserCase(mock_create_user_port)


@pytest.fixture
def assign_role_case(mock_assign_role_port) -> AssignRealmRoleCase:
    return AssignRealmRoleCase(mock_assign_role_port)


@pytest.fixture
def show_me_case(mock_show_current_port) -> ShowMeCase:
    return ShowMeCase(mock_show_current_port)


@pytest.fixture
def show_user_case(mock_show_user_port) -> ShowUserCase:
    return ShowUserCase(mock_show_user_port)


@pytest.fixture
def show_users_case(mock_show_users_port) -> ShowUsersCase:
    return ShowUsersCase(mock_show_users_port)


@pytest.fixture
def show_active_users_case(
    mock_show_active_users_port,
) -> ShowActiveUsersCase:
    return ShowActiveUsersCase(mock_show_active_users_port)


@pytest.fixture
def show_inactive_users_case(mock_show_users_port) -> ShowInactiveUsersCase:
    return ShowInactiveUsersCase(mock_show_users_port)


@pytest.fixture
def show_users_count_case(
    mock_show_users_count_port,
) -> ShowUsersCountCase:
    return ShowUsersCountCase(mock_show_users_count_port)


@pytest.fixture
def show_active_users_count_case(
    mock_show_active_users_count_port,
) -> ShowActiveUsersCountCase:
    return ShowActiveUsersCountCase(mock_show_active_users_count_port)


@pytest.fixture
def show_inactive_users_count_case(
    mock_show_users_count_port,
    mock_show_active_users_count_port,
) -> ShowInactiveUsersCountCase:
    return ShowInactiveUsersCountCase(
        mock_show_users_count_port,
        mock_show_active_users_count_port,
    )


@pytest.fixture
def close_me_case(
    mock_show_row_user_port,
    mock_close_current_port,
) -> CloseMeCase:
    return CloseMeCase(mock_show_row_user_port, mock_close_current_port)


@pytest.fixture
def restore_me_case(
    mock_show_row_users_port,
    mock_update_current_port,
    mock_restore_current_port,
) -> RestoreMeCase:
    return RestoreMeCase(
        _show_row_users_port=mock_show_row_users_port,
        _update_current_port=mock_update_current_port,
        _restore_current_port=mock_restore_current_port,
    )


@pytest.fixture
def update_me_case(
    mock_show_row_user_port,
    mock_update_current_port,
) -> UpdateMeCase:
    return UpdateMeCase(mock_show_row_user_port, mock_update_current_port)


@pytest.fixture
def set_password_case(mock_show_users_port) -> SetPasswordCase:
    return SetPasswordCase(mock_show_users_port)


@pytest.fixture
def delete_user_case(mock_delete_user_port) -> DeleteUserCase:
    return DeleteUserCase(mock_delete_user_port)


@pytest.fixture
def remove_role_case(mock_remove_role_port) -> RemoveRealmRoleCase:
    return RemoveRealmRoleCase(mock_remove_role_port)
