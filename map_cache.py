from functools import lru_cache, wraps
import time


def hourly_cache(maxsize):
    """Bound both memory and the age of responses from live providers."""
    def decorate(fn):
        @lru_cache(maxsize=maxsize)
        def cached(hour, *args, **kwargs):
            return fn(*args, **kwargs)

        @wraps(fn)
        def call(*args, **kwargs):
            return cached(int(time.time() // 3600), *args, **kwargs)
        call.cache_clear = cached.cache_clear
        return call
    return decorate
