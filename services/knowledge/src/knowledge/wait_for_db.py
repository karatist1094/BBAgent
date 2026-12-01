import logging
import os
import time

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from knowledge.config import settings

logger = logging.getLogger("knowledge.startup")


def wait_for_db(timeout_seconds: float | None = None, interval_seconds: float = 1.0) -> None:
    """Block until PostgreSQL accepts connections or raise after bounded timeout."""
    timeout = (
        timeout_seconds
        if timeout_seconds is not None
        else float(os.getenv("DB_WAIT_SECONDS", "30"))
    )
    deadline = time.monotonic() + max(timeout, 0.0)
    url = settings.sqlalchemy_url()
    last_exc: Exception | None = None
    while True:
        probe_engine = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 3})
        try:
            with probe_engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return
        except (SQLAlchemyError, OSError) as exc:
            last_exc = exc
            if time.monotonic() >= deadline:
                logger.error("database_wait_timed_out", extra={"reason_type": type(exc).__name__})
                raise
            time.sleep(interval_seconds)
        finally:
            probe_engine.dispose()
    if last_exc is not None:  # pragma: no cover
        raise last_exc


def main() -> None:
    wait_for_db()


if __name__ == "__main__":
    main()
