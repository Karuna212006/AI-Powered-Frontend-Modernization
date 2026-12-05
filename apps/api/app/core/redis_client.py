import time
from collections import defaultdict
from threading import Lock
from typing import Any, cast

import redis

from app.core.config import get_settings


class RedisStore:
    """Redis client wrapper with honest degraded in-memory fallback when Redis is offline."""

    def __init__(self, redis_url: str) -> None:
        self._redis_url = redis_url
        self._client: redis.Redis | None = None
        self._memory_revoked: dict[str, float] = {}
        self._memory_rate: dict[str, list[float]] = defaultdict(list)
        self._lock = Lock()

    def _get_client(self) -> redis.Redis | None:
        if self._client is None:
            self._client = redis.Redis.from_url(
                self._redis_url, decode_responses=True, socket_connect_timeout=0.5, socket_timeout=0.5
            )
        return self._client

    def ping(self) -> bool:
        try:
            client = self._get_client()
            return bool(client and client.ping())
        except Exception:
            return False

    def revoke_jti(self, jti: str, ttl_seconds: int) -> None:
        ttl = max(ttl_seconds, 1)
        try:
            client = self._get_client()
            if client is not None:
                client.setex(f"revoked_jti:{jti}", ttl, "1")
                return
        except Exception:
            pass
        with self._lock:
            self._memory_revoked[jti] = time.time() + ttl

    def is_jti_revoked(self, jti: str) -> bool:
        try:
            client = self._get_client()
            if client is not None:
                return bool(client.exists(f"revoked_jti:{jti}"))
        except Exception:
            pass
        with self._lock:
            exp = self._memory_revoked.get(jti)
            if exp is None:
                return False
            if exp < time.time():
                del self._memory_revoked[jti]
                return False
            return True

    def check_rate_limit(self, key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        """Return (allowed, remaining) for a fixed sliding window."""
        now = time.time()
        try:
            client = self._get_client()
            if client is not None:
                redis_key = f"rl:{key}:{int(now // window_seconds)}"
                count = int(cast(Any, client.incr(redis_key)))
                if count == 1:
                    client.expire(redis_key, window_seconds)
                return count <= limit, max(limit - count, 0)
        except Exception:
            pass

        with self._lock:
            cutoff = now - window_seconds
            timestamps = [ts for ts in self._memory_rate[key] if ts > cutoff]
            timestamps.append(now)
            self._memory_rate[key] = timestamps
            count = len(timestamps)
            return count <= limit, max(limit - count, 0)


_store: RedisStore | None = None


def get_redis_store() -> RedisStore:
    global _store
    if _store is None:
        _store = RedisStore(get_settings().redis_url)
    return _store
