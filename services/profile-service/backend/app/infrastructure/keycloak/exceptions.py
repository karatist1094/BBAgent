from app.common.exceptions.base import BaseError


class KeycloakAuthError(BaseError):
    pass


class GeneralKeycloakError(BaseError):
    pass


class GeneralKeycloakConnectionError(BaseError):
    pass
