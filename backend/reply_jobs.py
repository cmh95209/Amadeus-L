"""Admission, progress and the save/cancel boundary for foreground replies."""

import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import threading
import time
from uuid import uuid4

# ---- TUNABLES ----
# Leaves room for cold local models and voice-first translation.
REPLY_DEADLINE_S = 720.0
SLOW_REPLY_S = 20.0


class Deadline(TimeoutError):
    pass


class Cancelled(Exception):
    pass


@dataclass(eq=False)
class Job:
    conversation_id: int
    request_id: str | None
    deadline: float | None
    recovery: bool = False
    id: str = field(default_factory=lambda: str(uuid4()))
    started: float = field(default_factory=time.monotonic)
    lock: object = field(default_factory=threading.RLock)
    state: str = "busy"
    on_outcome: object = None
    on_cancel: object = None
    interrupt_model: bool = False
    cancel_request: object = field(default=None, repr=False)
    armed: bool = False
    anchor_id: int | None = None
    status: tuple[str, str] = ("thinking", "")
    listeners: list = field(default_factory=list)
    undo: list = field(default_factory=list)
    waiters: list = field(default_factory=list)

    def publish(self, step, text=""):
        with self.lock:
            if self.state not in ("busy", "done"):
                return
            status = (step, text)
            if status != self.status:
                self.status = status
                for listener in self.listeners:
                    listener(step, text)

    def listen(self, listener):
        with self.lock:
            self.listeners.append(listener)
            listener(*self.status)


_lock = threading.Lock()
_jobs = {}
_active = {}
_background = None
_yielding = set()          # jobs that give way to a new foreground reply
_foreground_generation = 0
_job = ContextVar("reply_job", default=None)
_trace = ContextVar("reply_trace", default=None)
_background_context = ContextVar("background_cancellation", default=None)


class BackgroundCancellation:
    def __init__(self):
        self._lock = threading.Lock()
        self._cancelled = False
        self._interrupt = None

    def cancel(self):
        with self._lock:
            if self._cancelled:
                return
            self._cancelled = True
            if self._interrupt is not None:
                self._interrupt()

    def check(self):
        with self._lock:
            if self._cancelled:
                raise Cancelled()

    @contextmanager
    def watch(self, interrupt):
        with self._lock:
            if self._cancelled:
                raise Cancelled()
            self._interrupt = interrupt
        try:
            yield
        finally:
            with self._lock:
                self._interrupt = None


@contextmanager
def background_work(cancellation, *, yield_to_foreground):
    global _background
    if yield_to_foreground:
        with _lock:
            if _jobs or _active:
                raise Cancelled()
            _background = cancellation
    marker = _background_context.set(cancellation)
    try:
        yield
    finally:
        _background_context.reset(marker)
        if yield_to_foreground:
            with _lock:
                if _background is cancellation:
                    _background = None


def background_cancellation():
    return _background_context.get()


def foreground_busy():
    with _lock:
        return bool(_jobs or _active)


def foreground_generation():
    with _lock:
        return _foreground_generation


def _foreground_started():
    global _foreground_generation
    _foreground_generation += 1
    if _background is not None:
        _background.cancel()
    for job in _yielding:
        with job.lock:
            job.state = "cancelled"
            if job.cancel_request is not None:
                job.cancel_request()


@contextmanager
def yielding(job, generation, own=None):
    """`job` is cancelled, its request included, as soon as a new foreground
    reply starts - or at once when one started after `generation`, or when
    another reply than `own` (the one `job` belongs to) is still being
    written or waiting its turn."""
    with _lock:
        if _foreground_generation != generation or any(
                other is not own and other.state == "busy"
                for other in (*_jobs.values(), *_active.values())):
            raise Cancelled()
        job.interrupt_model = True
        _yielding.add(job)
    try:
        yield
    finally:
        with _lock:
            _yielding.discard(job)


def claim(conversation_id, request_id=None, *, recovery=False):
    with _lock:
        if conversation_id in _jobs:
            return None
        job = Job(conversation_id, request_id, time.monotonic() + REPLY_DEADLINE_S, recovery)
        _jobs[conversation_id] = job
        _foreground_started()
        return job


def cancellable(job, on_outcome, on_cancel=None):
    """Register after the recovery record can be written."""
    with job.lock:
        job.on_outcome = on_outcome
        job.on_cancel = on_cancel
        with _lock:
            _active[job.id] = job
            job.armed = True
            if _jobs.get(job.conversation_id) is not job:
                _foreground_started()


def current(conversation_id):
    with _lock:
        return _jobs.get(conversation_id)


def finish(job):
    with job.lock:
        if job.state == "busy":
            _set_state(job, "settled")
        with _lock:
            if _jobs.get(job.conversation_id) is job:
                del _jobs[job.conversation_id]
            _active.pop(job.id, None)


def _settle(job, state):
    for undo in reversed(job.undo):
        undo()
    job.undo.clear()
    if job.on_outcome is not None:
        job.on_outcome(state)
    _set_state(job, state)


def _set_state(job, state):
    job.state = state
    for waiter in job.waiters:
        waiter.set()
    job.waiters.clear()


def wait_until_settled(job, event):
    with job.lock:
        if job.state == "busy":
            job.waiters.append(event)
        else:
            event.set()
    try:
        event.wait()
    finally:
        with job.lock:
            if event in job.waiters:
                job.waiters.remove(event)


def fail(job):
    with job.lock:
        if job.state == "busy":
            _settle(job, "failed")
        return job.state


def cancel(conversation_id, job_id):
    with _lock:
        job = _active.get(job_id)
    if job is None or job.conversation_id != conversation_id:
        return "settled"
    with job.lock:
        if job.state == "busy":
            _settle(job, "cancelled")
            finish(job)
            if job.cancel_request is not None:
                job.cancel_request()
            if job.on_cancel is not None:
                job.on_cancel()
        return job.state


def active_job():
    return _job.get()


def check_cancelled():
    job = active_job()
    if job is not None and job.state == "cancelled":
        raise Cancelled()


def progress_fields(job):
    if job is None or not job.recovery:
        return {}
    with job.lock:
        step, text = job.status
        return {"step": step, "text": text, "slow": time.monotonic() - job.started >= SLOW_REPLY_S,
                "job_id": job.id if job.armed and job.state == "busy" else None}


def effect(write, undo):
    """Serialize optional early web effects with cancellation."""
    job = active_job()
    if job is None or not job.recovery:
        return write()
    with job.lock:
        remaining()
        result = write()
        if job.state == "busy":
            job.undo.append(lambda: undo(result))
        return result


def commit(write, *, allow_expired=False):
    job = active_job()
    if job is None:
        return write()
    with job.lock:
        if allow_expired:
            check_cancelled()
        else:
            remaining()
        result = write()
        _set_state(job, "done")
        job.undo.clear()
        return result


def run_model_request(send, timeout, *, interrupt=False):
    """Run one async HTTP request in the caller and wait for transport cleanup."""
    job = active_job() if interrupt else None

    async def run():
        loop = asyncio.get_running_loop()
        task = asyncio.current_task()
        if job is not None:
            with job.lock:
                check_cancelled()
                job.cancel_request = lambda: loop.call_soon_threadsafe(task.cancel)
        try:
            return await asyncio.wait_for(send(), timeout)
        finally:
            if job is not None:
                with job.lock:
                    job.cancel_request = None
                check_cancelled()

    try:
        return asyncio.run(run())
    except asyncio.CancelledError as exc:
        check_cancelled()
        raise RuntimeError("Model request was interrupted") from exc


@contextmanager
def work(job, *, trace=None):
    token = _job.set(job)
    trace_token = _trace.set(trace)
    try:
        yield
    finally:
        _trace.reset(trace_token)
        _job.reset(token)


def report(step, text=""):
    if (job := active_job()) is not None:
        job.publish(step, text)


def trace(event, **fields):
    if (write := _trace.get()) is not None:
        write(event, **fields)


@contextmanager
def reserve(seconds):
    """Work inside must end this long before the reply's deadline, so what is
    already finished can still be saved."""
    job = active_job()
    if job is None or job.deadline is None:
        yield
        return
    deadline = job.deadline
    job.deadline = deadline - seconds
    try:
        yield
    finally:
        job.deadline = deadline


def remaining(limit=None):
    job = active_job()
    if job is None:
        return limit
    check_cancelled()
    if job.deadline is None:
        return limit
    left = job.deadline - time.monotonic()
    if left <= 0:
        raise Deadline("The reply took too long.")
    return left if limit is None else min(left, limit)
