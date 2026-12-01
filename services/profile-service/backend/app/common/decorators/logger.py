import functools
from typing import Awaitable, Callable

from loguru import logger


def logfunc[T, **P](func: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
    @functools.wraps(func)
    async def wrapped(*args: P.args, **kwargs: P.kwargs) -> T:

        logger.debug(f"{func.__name__} - start", extra={"args": args, "kwargs": kwargs})

        result: T | None = None
        try:
            result = await func(*args, **kwargs)
        finally:
            logger.debug(
                f"{func.__name__} - end", extra={"response": result if result else ""}
            )

        return result

    return wrapped
