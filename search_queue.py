"""Bounded round-robin admission for discovery. One ticket per waiting request."""
from collections import deque
from concurrent.futures import CancelledError, ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Condition, Event, Lock
from time import monotonic

import amap_budget
import map_cache

_stop = ContextVar("search_stop", default=None)
_registry = {}
_lock = Lock()


@contextmanager
def job_window(job_id):
    event = Event()
    token = _stop.set(event)
    with _lock:
        _registry[job_id] = event
    try:
        yield
    finally:
        with _lock:
            _registry.pop(job_id, None)
        _stop.reset(token)


def cancel_job(job_id):
    with _lock:
        event = _registry.get(job_id)
        if event:
            event.set()
    with queue.condition:
        queue.condition.notify_all()


def _run(fn, args, deadline, cancelled):
    if cancelled():
        raise CancelledError()
    if monotonic() >= deadline:
        return (), "queue_timeout", {}
    with map_cache.request_window(deadline, cancelled) as events:
        rows = tuple(fn(*args))
    if monotonic() > deadline:
        return (), "upstream_timeout", dict(events)
    state = next((k for k in ("quota", "upstream_timeout", "provider_error", "backoff", "keyword_busy")
                  if events.get(k)), "ok" if rows else "empty")
    return rows, state, dict(events)


class FairQueue:
    def __init__(self, workers=5, max_waiting=10):
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="sights")
        self.free = workers
        self.max_waiting = max_waiting
        self.waiting = deque()
        self.condition = Condition()

    def submit(self, fn, *args):
        return amap_budget.submit(self.pool, fn, *args)

    def release(self, future):
        with self.condition:
            self.free += 1
            self.condition.notify_all()

    def dispatch(self, calls, deadline):
        """Callers retain unsent work. The executor never holds a second backlog."""
        ticket = object()
        stop = _stop.get() or Event()
        pending = {}
        results = [((), "queue_timeout", {})] * len(calls)
        cursor = 0
        with self.condition:
            if len(self.waiting) >= self.max_waiting:
                return [((), "rejected", {})] * len(calls)
            if calls:
                self.waiting.append(ticket)
            try:
                while cursor < len(calls) or pending:
                    if stop.is_set():
                        raise CancelledError()
                    for future, index in list(pending.items()):
                        if future.done():
                            results[index] = future
                            del pending[future]
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        break
                    if cursor < len(calls) and self.free and self.waiting[0] is ticket:
                        fn, args = calls[cursor]
                        future = self.submit(_run, fn, args, deadline, stop.is_set)
                        self.free -= 1
                        pending[future] = cursor
                        future.add_done_callback(self.release)
                        cursor += 1
                        self.waiting.popleft()
                        if cursor < len(calls):
                            self.waiting.append(ticket)
                        self.condition.notify_all()
                    elif pending or cursor < len(calls):
                        self.condition.wait(remaining)
            finally:
                if ticket in self.waiting:
                    self.waiting.remove(ticket)
                    self.condition.notify_all()
                for future, index in pending.items():
                    future.cancel()
                    results[index] = ((), "upstream_timeout", {})
        return results


queue = FairQueue()
