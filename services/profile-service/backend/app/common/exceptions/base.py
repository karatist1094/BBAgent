class BaseError(Exception):
    def __init__(self, *, status_code: int, description: str | None = None):
        self.status_code = status_code
        self.description = description
        self.title = self.__class__.__name__
