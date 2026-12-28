"""Bounded success caches and request-scoped provider failure evidence."""
from collections import OrderedDict, Counter
from concurrent.futures import CancelledError, Future
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from http.client import HTTPException
from threading import Lock
import time

_report = ContextVar("provider_failure_report", default=None)
_window = ContextVar("provider_wait_window", default=None)
_events = ContextVar("provider_events", default=None)
_trace = ContextVar("query_stages", default=None)
_RETRY_SECONDS = 60
_PROVIDER_ERRORS = (OSError, HTTPException, ValueError, KeyError, TypeError, IndexError, AttributeError)


class WindowExpired(TimeoutError):
    """The local caller expired. Do not apply a provider cooldown."""


class LocalDenial(Exception):
    """Only this caller cannot dispatch. Other callers can still try."""


@contextmanager
def request_window(deadline=None, cancelled=None):
    """A monotonic deadline and cancellation callback belong to this caller alone."""
    events = Counter()
    window = _window.set((deadline, cancelled))
    token = _events.set(events)
    try:
        yield events
    finally:
        _events.reset(token)
        _window.reset(window)


def record_event(name):
    events = _events.get()
    if events is not None:
        events[name] += 1


@contextmanager
def query_stages():
    """Track this task only. A shared response never copies the producer's send count."""
    stages = Counter()
    token = _trace.set(stages)
    try:
        yield
    finally:
        _trace.reset(token)
        if _events.get() is not None:
            _events.get().update(stages)


def stage(name, count=1):
    stages = _trace.get()
    if stages is not None:
        stages[name] += count


def check_window():
    """Return the next wait interval, polling only when cancellation is possible."""
    if _window.get() is None:
        return None
    deadline, cancelled = _window.get()
    if cancelled is not None and cancelled():
        raise CancelledError()
    remaining = None if deadline is None else deadline - time.monotonic()
    if remaining is not None and remaining <= 0:
        raise WindowExpired()
    if cancelled is not None:
        return min(.05, remaining) if remaining is not None else .05
    return remaining


@contextmanager
def provider_lock(lock, timeout=None):
    """Stop waiting for a serialized provider when this request is no longer live."""
    until = None if timeout is None else time.monotonic() + timeout
    while True:
        interval = check_window()
        if until is not None:
            remaining = max(0, until - time.monotonic())
            interval = remaining if interval is None else min(interval, remaining)
        if lock.acquire(timeout=-1 if interval is None else interval):
            break
        if until is not None and interval >= remaining:
            yield False
            return
    try:
        check_window()
        yield True
    finally:
        lock.release()


class SingleFlight:
    """One producer per key, no global lock while producing or waiting."""
    def __init__(self):
        self.pending = {}
        self.lock = Lock()

    def run(self, key, produce):
        while True:
            check_window()
            with self.lock:
                job = self.pending.get(key)
                if job is None:
                    self.pending[key] = job = Future()
                    break
            record_event("shared_wait")
            while not job.done():
                interval = check_window()
                try:
                    job.result(timeout=interval)
                except (TimeoutError, CancelledError):
                    # A local timeout and a producer TimeoutError are distinct.
                    # Read the final result again only after checking our window.
                    continue
            check_window()
            if job.cancelled():
                # The producer was cancelled before dispatch. Elect a new owner.
                continue
            value, events = job.result()
            if _events.get() is not None:
                _events.get().update(events)
            return value, True

        events = Counter()
        token = _events.set(events)
        try:
            value = produce()
        except (WindowExpired, CancelledError, LocalDenial):
            with self.lock:
                del self.pending[key]
            job.cancel()
            raise
        except BaseException as exc:
            job.set_exception(exc)
            raise
        else:
            job.set_result((value, events))
        finally:
            _events.reset(token)
            if _events.get() is not None:
                _events.get().update(events)
            if not job.cancelled():
                with self.lock:
                    del self.pending[key]
        # An already dispatched response still belongs to other live waiters.
        check_window()
        return value, False


@contextmanager
def capture_failures():
    """Emit a stable deduplicated snapshot, including failures from copied contexts."""
    failures = []
    pending = set()
    lock = Lock()
    token = _report.set((pending, lock))
    try:
        yield failures
    finally:
        _report.reset(token)
        with lock:
            failures.extend(sorted(pending))


def report_failure(source):
    # Only static provider names, never query arguments, keys, or exception strings.
    current = _report.get()
    if current is not None:
        pending, lock = current
        with lock:
            pending.add(source)


def hourly_cache(maxsize, *, fallback=None, source=None):
    """Cache successful responses, including empty results, by hour.

    An optional fallback factory opts a single upstream into a short backoff.
    AMap has a separate durable budget and provider-specific cooldowns.
    """
    def decorate(fn):
        flights = SingleFlight()
        rows = OrderedDict()
        until = OrderedDict()
        lock = Lock()
        label = source or f"{fn.__module__}.{fn.__name__}"

        @wraps(fn)
        def call(*args, **kwargs):
            hour = int(time.time() // 3600)
            key = (args, tuple(sorted(kwargs.items())))
            cache_key = hour, key

            def load():
                with lock:
                    if cache_key in rows:
                        rows.move_to_end(cache_key)
                        record_event("cache_hit")
                        return rows[cache_key]
                    if key in until and until[key] > time.monotonic():
                        record_event("backoff")
                        return unavailable
                try:
                    value = fn(*args, **kwargs)
                except WindowExpired:
                    raise
                except _PROVIDER_ERRORS as exc:
                    if fallback is None:
                        raise
                    record_event("upstream_timeout" if isinstance(exc, TimeoutError) else "provider_error")
                    with lock:
                        until[key] = time.monotonic() + _RETRY_SECONDS
                        until.move_to_end(key)
                        if len(until) > maxsize:
                            until.popitem(last=False)
                    return unavailable
                with lock:
                    until.pop(key, None)
                    rows[cache_key] = value
                    if len(rows) > maxsize:
                        rows.popitem(last=False)
                return value

            value, _ = flights.run(cache_key, load)
            if value is not unavailable:
                return value
            report_failure(label)
            return fallback()

        unavailable = object()

        def clear():
            with lock:
                until.clear()
                rows.clear()
        call.cache_clear = clear
        return call
    return decorate
