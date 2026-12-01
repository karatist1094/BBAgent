from app.common.exceptions.base import BaseError


class CreateUserError(BaseError):
    pass


class ShowUserError(BaseError):
    pass


class CloseUserError(BaseError):
    pass


class RestoreUserError(BaseError):
    pass


class DeleteUserError(BaseError):
    pass


class UpdateUserError(BaseError):
    pass


class SetPasswordError(BaseError):
    pass


class AssignRoleError(BaseError):
    pass


class RemoveRoleError(BaseError):
    pass
