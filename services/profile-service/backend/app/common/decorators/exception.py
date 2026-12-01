import functools
from typing import Awaitable, Callable

from fastapi import status
from keycloak import KeycloakAuthenticationError, KeycloakConnectionError, KeycloakError

from app.infrastructure.keycloak.exceptions import (
    GeneralKeycloakConnectionError,
    GeneralKeycloakError,
    KeycloakAuthError,
)


def kcerrorfunc[T, **P](func: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
    @functools.wraps(func)
    async def wrapped(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            result = await func(*args, **kwargs)
            return result

        except KeycloakAuthenticationError as exc:
            raise KeycloakAuthError(
                description="Keycloak auth failed",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc
        except KeycloakConnectionError as exc:
            raise GeneralKeycloakConnectionError(
                description="Keycloak server is not available",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        except KeycloakError as exc:
            raise GeneralKeycloakError(
                description=str(exc),
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

    return wrapped


def kcerrorfunc_sync[T, **P](func: Callable[P, T]) -> Callable[P, T]:
    @functools.wraps(func)
    def wrapped(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            result = func(*args, **kwargs)
            return result

        except KeycloakAuthenticationError as exc:
            raise KeycloakAuthError(
                description="Keycloak auth failed",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc
        except KeycloakConnectionError as exc:
            raise GeneralKeycloakConnectionError(
                description="Keycloak server is not available",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        except KeycloakError as exc:
            raise GeneralKeycloakError(
                description=str(exc),
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

    return wrapped
