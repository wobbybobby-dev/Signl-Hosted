"""Tiny cache: Redis when REDIS_URL is set, otherwise in-process memory.

Used for two things:
  1. caching Instagram API responses so repeat page loads don't burn calls
  2. counting calls per user per hour to stay under the rate limit
"""
import json
import threading
import time


class MemoryCache:
    def __init__(self):
        self._data = {}
        self._lock = threading.Lock()

    def _alive(self, key):
        item = self._data.get(key)
        if item is None:
            return None
        value, expires = item
        if expires and expires < time.time():
            self._data.pop(key, None)
            return None
        return item

    def get(self, key):
        with self._lock:
            item = self._alive(key)
            return item[0] if item else None

    def set(self, key, value, ttl=None):
        with self._lock:
            self._data[key] = (value, time.time() + ttl if ttl else None)

    def incr(self, key, ttl):
        with self._lock:
            item = self._alive(key)
            if item is None:
                self._data[key] = (1, time.time() + ttl)
                return 1
            value, expires = item
            self._data[key] = (value + 1, expires)
            return value + 1

    def clear(self):
        with self._lock:
            self._data.clear()


class RedisCache:
    def __init__(self, url):
        import redis  # optional dependency

        self.r = redis.Redis.from_url(url)

    def get(self, key):
        raw = self.r.get(key)
        return json.loads(raw) if raw is not None else None

    def set(self, key, value, ttl=None):
        self.r.set(key, json.dumps(value), ex=ttl)

    def incr(self, key, ttl):
        pipe = self.r.pipeline()
        pipe.incr(key)
        pipe.expire(key, ttl, nx=True)
        return pipe.execute()[0]

    def clear(self):
        self.r.flushdb()


_cache = None


def get_cache(redis_url=""):
    global _cache
    if _cache is None:
        if redis_url:
            try:
                _cache = RedisCache(redis_url)
                _cache.r.ping()
            except Exception:
                _cache = MemoryCache()
        else:
            _cache = MemoryCache()
    return _cache
