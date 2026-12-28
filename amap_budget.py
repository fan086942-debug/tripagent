"""Trip-wide AMap limits. Only endpoint names and anonymous counters leave memory."""
from collections import Counter, defaultdict
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
import logging
import os
from threading import Lock


_current = ContextVar("amap_trip", default=None)
_city = ContextVar("amap_city", default=None)
_preview = ContextVar("amap_preview", default=False)
_channel = ContextVar("amap_discovery_channel", default="")
_EXTRA_LIMITS = {"grade": 1, "type": 1, "seed": 2, "recovery": 1}
_log = logging.getLogger("tripagent.amap")


def _limit(name, default):
    try:
        return max(0, int(os.getenv(name, str(default))))
    except ValueError:
        return 0


def service_group(path):
    if path.startswith(("v5/place/", "v3/place/")):
        return "search"
    if path.startswith(("v3/geocode/", "v3/direction/", "v5/direction/")) or path == "v3/distance":
        return "lbs"
    return "unknown"


def monthly_limits():
    return {
        "search": _limit("TRIPAGENT_AMAP_SEARCH_MONTHLY_LIMIT", 5000),
        "lbs": _limit("TRIPAGENT_AMAP_LBS_MONTHLY_LIMIT", 150000),
    }


class Budget:
    def __init__(self):
        self.trip_limit = _limit("TRIPAGENT_AMAP_TRIP_LIMIT", 20)
        self.city_limit = _limit("TRIPAGENT_AMAP_CITY_LIMIT", 10)
        self._lock = Lock()
        self._closed = False
        self._used = 0
        self._city_used = Counter()
        self._extra = Counter()
        self._metrics = defaultdict(lambda: defaultdict(Counter))

    def _remaining(self, city_id):
        if self._closed:
            return 0
        return min(self.trip_limit - self._used, self.city_limit - self._city_used[city_id])

    def snapshot(self):
        with self._lock:
            services = Counter()
            for endpoints in self._metrics.values():
                for path, counts in endpoints.items():
                    services[service_group(path)] += counts["attempts"]
            return {
                "attempts": self._used,
                "service_attempts": dict(services),
                "cities": {str(i): {path: dict(counts) for path, counts in endpoints.items()}
                           for i, endpoints in enumerate(self._metrics.values(), 1)}
            }


@contextmanager
def trip():
    """Nested schedules, including multi-city legs, reuse the outer budget."""
    current = _current.get()
    if current is not None:
        yield current
        return
    budget = Budget()
    token = _current.set(budget)
    try:
        yield budget
    finally:
        _current.reset(token)
        with budget._lock:
            budget._closed = True  # Reject late work that inherited this context.
        _log.info("AMap trip %s", budget.snapshot())


@contextmanager
def city(city_token):
    with trip() as budget:
        token = _city.set(city_token)
        try:
            yield budget
        finally:
            _city.reset(token)


@contextmanager
def preview(city_token):
    """Preview requests share the daily ledger but have their own sub-limit."""
    with city(city_token) as budget:
        token = _preview.set(True)
        try:
            yield budget
        finally:
            _preview.reset(token)


def is_preview():
    return _preview.get()


def expansion_mode():
    if not _current.get() or _city.get() is None or is_preview():
        return "base"
    mode = os.getenv("TRIPAGENT_E2_MODE", "full")
    return mode if mode in {"grade", "type", "full"} else "base"


@contextmanager
def discovery_channel(name):
    token = _channel.set(name)
    try:
        yield
    finally:
        _channel.reset(token)


def may_recover():
    if _channel.get() not in ("base", "grade", "type", "seed") or expansion_mode() == "base":
        return False
    budget = _current.get()
    with budget._lock:
        return (not budget._extra[_city.get(), "recovery"] and
                budget._remaining(_city.get()) > hospitality_reserve())


def request_scope():
    """Do not merge preview traffic with planning requests or other city scopes."""
    return _preview.get(), _city.get()


def hospitality_reserve():
    # Keep capacity for one nearby meal query and one overnight stay query.
    return 2 if _current.get() is not None else 0


def submit(executor, fn, *args, **kwargs):
    return executor.submit(copy_context().run, fn, *args, **kwargs)


def remaining():
    budget = _current.get()
    if budget is None:
        return float("inf")
    with budget._lock:
        return budget._remaining(_city.get())


def record(path, event, amount=1):
    budget = _current.get()
    if budget is not None:
        with budget._lock:
            budget._metrics[_city.get()][path][event] += amount


def reserve(path, reserve_day):
    """Atomically check the shared trip counters before debiting SQLite."""
    budget = _current.get()
    if budget is None:
        return reserve_day(path)
    city_id = _city.get()
    with budget._lock:
        stats = budget._metrics[city_id][path]
        if budget._remaining(city_id) <= 0:
            stats["trip_limit" if budget._used >= budget.trip_limit else "city_limit"] += 1
            return False
        channel = _channel.get()
        extra = channel in _EXTRA_LIMITS
        if extra and budget._extra[city_id, channel] >= _EXTRA_LIMITS[channel]:
            stats["expansion_limit"] += 1
            return False
        if (extra or path == "v3/distance") and budget._remaining(city_id) <= hospitality_reserve():
            stats["hospitality_reserved"] += 1
            return False
        if not reserve_day(path):
            stats["daily_unavailable"] += 1
            return False
        budget._used += 1
        budget._city_used[city_id] += 1
        if extra:
            budget._extra[city_id, channel] += 1
            stats[channel + "_attempts"] += 1
        stats["attempts"] += 1
        return True
