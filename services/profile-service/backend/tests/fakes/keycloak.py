from dataclasses import dataclass, field
from uuid import uuid4

from keycloak import KeycloakGetError, KeycloakPostError


class FakeKeycloakOpenID:
    """Минимальная замена KeycloakOpenID для интеграционных тестов."""

    def __init__(
        self,
        users: dict[str, dict],
        tokens: dict[str, str],
    ) -> None:
        self.users = users
        self.tokens = tokens

    async def a_decode_token(self, token: str) -> dict:
        user_id = self.tokens.get(token)
        if user_id is None or user_id not in self.users:
            raise ValueError("Token format unrecognized")

        user = self.users[user_id]
        return {
            "sub": user["id"],
            "preferred_username": user["username"],
            "given_name": user.get("firstName"),
            "email": user.get("email"),
            "email_verified": user.get("emailVerified", True),
            "realm_access": {"roles": user.get("realmRoles", [])},
        }

    async def a_userinfo(self, token: str) -> dict:
        user_id = self.tokens.get(token)
        if user_id is None or user_id not in self.users:
            raise KeycloakGetError("Invalid token")

        user = self.users[user_id]
        return {
            "sub": user["id"],
            "email_verified": user.get("emailVerified", True),
            "preferred_username": user["username"],
            "email": user["email"],
            "name": " ".join(
                part for part in (user.get("firstName"), user.get("lastName")) if part
            )
            or None,
            "given_name": user.get("firstName"),
            "family_name": user.get("lastName"),
        }

    async def a_token(self, username: str, password: str) -> dict:
        if password != "ValidPass123!":
            raise KeycloakPostError("Invalid credentials")

        return {"access_token": f"token-for-{username}", "expires_in": 300}


class FakeKeycloakAdmin:
    """Минимальная замена KeycloakAdmin для интеграционных тестов."""

    def __init__(self, openid: FakeKeycloakOpenID) -> None:
        self.openid = openid
        self.users = openid.users
        self.logged_out: set[str] = set()
        self.created_payloads: list[dict] = []

    def _filtered(self, query: dict | None) -> list[dict]:
        query = query or {}
        users = list(self.users.values())

        if username := query.get("username"):
            users = [user for user in users if user.get("username") == username]

        if email := query.get("email"):
            users = [user for user in users if user.get("email") == email]

        if "enabled" in query:
            enabled = str(query["enabled"]).lower() == "true"
            users = [user for user in users if bool(user.get("enabled")) is enabled]

        if "emailVerified" in query:
            verified = str(query["emailVerified"]).lower() == "true"
            users = [
                user for user in users if bool(user.get("emailVerified")) is verified
            ]

        offset = int(query.get("first", 0))
        limit = query.get("max")
        if limit is None:
            return users[offset:]
        return users[offset : offset + int(limit)]

    async def a_get_user(self, user_id: str) -> dict:
        if user_id not in self.users:
            raise KeycloakGetError("User not found")
        return self.users[user_id]

    async def a_get_users(self, query: dict | None = None) -> list[dict]:
        return self._filtered(query)

    async def a_create_user(self, payload: dict) -> str:
        user_id = str(uuid4())
        self.created_payloads.append(payload)
        self.users[user_id] = {
            "id": user_id,
            "username": payload["username"],
            "email": payload.get("email"),
            "emailVerified": payload.get("emailVerified", False),
            "enabled": payload.get("enabled", True),
            "firstName": payload.get("firstName"),
            "lastName": payload.get("lastName"),
            "attributes": payload.get("attributes", {}),
            "realmRoles": [],
        }
        return user_id

    async def a_update_user(self, user_id: str, payload: dict) -> None:
        if user_id not in self.users:
            raise KeycloakGetError("User not found")
        self.users[user_id].update(payload)

    async def a_delete_user(self, user_id: str) -> None:
        if user_id not in self.users:
            raise KeycloakGetError("User not found")
        del self.users[user_id]

    async def a_users_count(self, query: dict | None = None) -> int:
        return len(self._filtered(query))

    async def a_get_realm_role(self, role: str) -> dict:
        return {"id": str(role), "name": str(role)}

    async def a_assign_realm_roles(
        self,
        user_id: str,
        roles: list[dict],
    ) -> None:
        if user_id not in self.users:
            raise KeycloakGetError("User not found")

        user_roles = self.users[user_id].setdefault("realmRoles", [])
        for role in roles:
            name = role["name"]
            if name not in user_roles:
                user_roles.append(name)

    async def a_delete_realm_roles_of_user(
        self,
        user_id: str,
        roles: list[dict],
    ) -> None:
        if user_id not in self.users:
            raise KeycloakGetError("User not found")

        user_roles = self.users[user_id].setdefault("realmRoles", [])
        for role in roles:
            name = role["name"]
            if name in user_roles:
                user_roles.remove(name)

    async def a_user_logout(self, user_id: str) -> None:
        self.logged_out.add(user_id)


@dataclass(slots=True)
class FakeKeycloak:
    """Общее состояние fake Keycloak для одного теста."""

    users: dict[str, dict] = field(default_factory=dict)
    tokens: dict[str, str] = field(default_factory=dict)
    openid: FakeKeycloakOpenID = field(init=False)
    admin: FakeKeycloakAdmin = field(init=False)

    def __post_init__(self) -> None:
        self.openid = FakeKeycloakOpenID(self.users, self.tokens)
        self.admin = FakeKeycloakAdmin(self.openid)
