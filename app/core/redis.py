import logging
from typing import Optional
from app.core.config import settings

logger = logging.getLogger(__name__)

redis_client = None

try:
    import redis
    redis_client = redis.from_url(
        settings.redis_url,
        decode_responses=True,
    )
except ImportError:
    logger.warning("Redis library not installed. Redis caching is disabled.")
except Exception as e:
    logger.warning(f"Could not connect to Redis at {settings.redis_url}: {e}")


def get_redis() -> Optional["redis.Redis"]:
    """Dependency / helper to retrieve the Redis client."""
    return redis_client
