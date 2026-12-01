"""Admission and cooperative deadlines for foreground replies."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import threading
import time

# ---- TUNABLES ----
# Leaves room for cold local models and voice-first translation.
REPLY_DEADLINE_S = 720.0


class Deadline(TimeoutError):
    pass


@dataclass(eq=False, frozen=True)
class Job:
    conversation_id: int
    request_id: str | None
    deadline: float


_lock = threading.Lock()
_jobs = {}
_deadline = ContextVar("reply_deadline", default=None)


def claim(conversation_id, request_id=None):
    with _lock:
        if conversation_id in _jobs:
            return None
        job = Job(conversation_id, request_id, time.monotonic() + REPLY_DEADLINE_S)
        _jobs[conversation_id] = job
        return job


def current(conversation_id):
    with _lock:
        return _jobs.get(conversation_id)


def finish(job):
    with _lock:
        if _jobs.get(job.conversation_id) is job:
            del _jobs[job.conversation_id]


@contextmanager
def work(job):
    token = _deadline.set(job.deadline)
    try:
        yield
    finally:
        _deadline.reset(token)


def remaining(limit=None):
    deadline = _deadline.get()
    if deadline is None:
        return limit
    left = deadline - time.monotonic()
    if left <= 0:
        raise Deadline("The reply took too long.")
    return left if limit is None else min(left, limit)
