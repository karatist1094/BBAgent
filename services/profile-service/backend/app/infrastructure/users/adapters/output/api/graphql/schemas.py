import strawberry
from dishka.integrations.fastapi import FromDishka, inject
from fastapi import Depends
from pydantic import ValidationError
from strawberry import Info
from strawberry.fastapi import GraphQLRouter

from app.common.dtos.users.dtos import AdminFullUserInfoDTO
from app.infrastructure.users.adapters.output.api.graphql.auth import (
    AdminPermission,
    get_current_admin_optional,
)
from app.infrastructure.users.adapters.output.api.schemas import QueryParamsSchema
from app.modules.users.service.facades import ShowUserFacade, ShowUsersCountFacade


@strawberry.type
class User:
    id: str
    username: str
    email: str | None
    emailVerified: bool
    enabled: bool
    firstName: str | None
    lastName: str | None


@strawberry.type
class UserPage:
    users: list[User]
    total_count: int
    has_next_page: bool


@strawberry.type
class UserQuery:
    @strawberry.field(
        permission_classes=[
            AdminPermission,
        ]
    )
    async def get_users(
        self,
        info: Info,
        offset: int = 0,
        limit: int = 20,
        is_all: bool = True,
        is_active: bool = False,
    ) -> UserPage:
        show_user_facade: ShowUserFacade = info.context["show_user_facade"]
        show_users_count_facade: ShowUsersCountFacade = info.context[
            "show_users_count_facade"
        ]

        try:
            query = QueryParamsSchema(offset=offset, limit=limit)
        except ValidationError as ve:
            raise ValueError("Invalid query params") from ve

        result = {"users": [], "total_count": 0, "has_next_page": False}
        if is_all:
            result["users"] = await show_user_facade.show_users(
                query.offset, query.limit
            )
            result["total_count"] = await show_users_count_facade.show_users_count()

        elif is_active and not is_all:
            result["users"] = await show_user_facade.show_active_users(
                query.offset, query.limit
            )
            result[
                "total_count"
            ] = await show_users_count_facade.show_active_users_count()

        elif not is_active and not is_all:
            result["users"] = await show_user_facade.show_inactive_users(
                query.offset, query.limit
            )
            result[
                "total_count"
            ] = await show_users_count_facade.show_inactive_users_count()

        if result["total_count"] > limit + offset:
            result["has_next_page"] = True

        users = [
            User(
                id=user.id,
                username=user.username,
                email=user.email,
                emailVerified=user.emailVerified,
                enabled=user.enabled,
                firstName=user.firstName,
                lastName=user.lastName,
            )
            for user in result["users"]
        ]

        return UserPage(
            users=users,
            total_count=result["total_count"],
            has_next_page=result["has_next_page"],
        )

    @strawberry.field(
        permission_classes=[
            AdminPermission,
        ]
    )
    async def get_user(self, user_id: str, info: Info) -> User:
        facade: ShowUserFacade = info.context["show_user_facade"]

        result = await facade.show_user(user_id)

        try:
            dto = AdminFullUserInfoDTO.model_validate(result)
        except ValidationError as ve:
            raise ValueError("Data mapping error") from ve

        return User(
            id=dto.id,
            username=dto.username,
            email=dto.email,
            emailVerified=dto.emailVerified,
            enabled=dto.enabled,
            firstName=dto.firstName,
            lastName=dto.lastName,
        )


@inject
async def get_context(
    show_user_facade: FromDishka[ShowUserFacade],
    show_users_count_facade: FromDishka[ShowUsersCountFacade],
    user=Depends(get_current_admin_optional),
) -> dict:
    return {
        "show_user_facade": show_user_facade,
        "show_users_count_facade": show_users_count_facade,
        "user": user,
    }


user_schema = strawberry.Schema(query=UserQuery)
admin_graphql_router = GraphQLRouter(
    path="/api/graphql",
    schema=user_schema,
    context_getter=get_context,
    tags=["admin-graphql"],
)
