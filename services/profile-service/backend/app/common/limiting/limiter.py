from slowapi import Limiter

from app.common.configs.redis import redis_config
from app.common.limiting.utils import get_remote_user


def setup_limiter() -> Limiter:
    return Limiter(
        get_remote_user,
        default_limits=["100/minute"],
        application_limits=["100/minute"],
        headers_enabled=True,
        storage_uri=redis_config.rate_db_url,
        in_memory_fallback_enabled=True,
        in_memory_fallback=["100/minute"],
        enabled=True,
    )


limiter = setup_limiter()
