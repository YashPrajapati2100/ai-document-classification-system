"""Counters shared across API processes.

RATE_LIMIT_BACKEND=redis (the production default) keeps the counters in Redis, so every API process enforces the same
limit. RATE_LIMIT_BACKEND=memory keeps them in this process only, which is right for development and tests. If Redis
can't be reached, counting falls back to this process and logs a warning, so a Redis outage weakens the limit but
never disables it.
"""
import logging
import threading
import time

from app import config

log = logging.getLogger(__name__)


class MemoryStore:
    def __init__(self):
        self._data = {}
        self._lock = threading.Lock()

    def incr(self, key, window):
        now = time.monotonic()
        with self._lock:
            count, expires = self._data.get(key, (0, 0.0))
            if expires <= now:  # the window has passed: start a new one
                count, expires = 0, now + window
            count += 1
            self._data[key] = (count, expires)
            return count

    def get(self, key):
        now = time.monotonic()
        with self._lock:
            count, expires = self._data.get(key, (0, 0.0))
            return count if expires > now else 0

    def delete(self, key):
        with self._lock:
            self._data.pop(key, None)


class RedisStore:
    def __init__(self, url):
        import redis
        self.client = redis.Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2)

    def incr(self, key, window):
        pipe = self.client.pipeline()
        pipe.incr(key)
        pipe.expire(key, window, nx=True)  # the window starts at the first failure
        count, _ = pipe.execute()
        return int(count)

    def get(self, key):
        return int(self.client.get(key) or 0)

    def delete(self, key):
        self.client.delete(key)


class SharedStore:
    def __init__(self, backend, url):
        self.memory = MemoryStore()
        self.redis = RedisStore(url) if backend == "redis" else None

    def _call(self, method, *args):
        if self.redis is not None:
            try:
                return getattr(self.redis, method)(*args)
            except Exception as e:  # Redis unreachable: count locally rather than stop enforcing
                log.warning("Rate-limit store unreachable; counting in this process only (%s)", type(e).__name__)
        return getattr(self.memory, method)(*args)

    def incr(self, key, window):
        return self._call("incr", key, window)

    def get(self, key):
        return self._call("get", key)

    def delete(self, key):
        return self._call("delete", key)


_stores = {}


def store():
    """One store per (backend, URL), so changing configuration takes effect without a restart."""
    key = (config.RATE_LIMIT_BACKEND, config.REDIS_URL)
    if key not in _stores:
        _stores[key] = SharedStore(*key)
    return _stores[key]
