from app.common.exceptions.base import BaseError


class SendEmailError(BaseError):
    pass


class TimeoutEmailError(BaseError):
    pass
