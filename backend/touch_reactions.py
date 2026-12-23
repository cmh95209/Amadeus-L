"""Recorded and generated Live2D reactions, scoped to the tapped conversation."""

from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
import os
from itertools import count
from pathlib import Path
import random
from tempfile import NamedTemporaryFile
from threading import Event, Lock
import time

import action_lines
import chat
from chat_interactions import INTERACTION_RESPONSES, LEGACY_ARM_ID, RECORDED_BY_SPOT
import display_lang
import memory as store
import reply_jobs
import stats
import touch_menu

# --- TUNABLES ---------------------------------------------------------------
MAX_BURST_TAPS = 32
MAX_BURST_MS = 1500
MAX_BUSY_TAPS = 64
MAX_BURSTS_PER_REACTION = 17 + len(touch_menu.MENU_ITEMS)
MAX_HOLD_MS = 3000
MAX_SINCE_MS = 24 * 60 * 60 * 1000
HEAD_TRUST_DELTA = 0.025
INTIMATE_TRUST_MIN = touch_menu.HIDDEN_TRUST
BLOCK_RETRIES = 1          # ask once more when the provider blocks a reply (safety filter)
GENERATION_WORKERS = 4
# Cloud reactions keep their original ceiling. Local reactions use the typed
# reply deadline and let the HTTP request time out in the generation call.
TOUCH_TIMEOUT_S = 90.0
# ---------------------------------------------------------------------------

NATURAL = "natural"
PRE_RECORDED = "pre-recorded"
MODES = (NATURAL, PRE_RECORDED)
_SETTING_FILE = "touch_reactions.txt"
_MAX_PAGE_ID = (1 << 53) - 1

_SPOT_ACTIONS = {
    "chest": "touched your chest",
    "left_breast": "brushed their hand against your left breast",
    "right_breast": "brushed their hand against your right breast",
    "lips": "touched your lips gently",
    "left_cheek": "poked your left cheek",
    "right_cheek": "poked your right cheek",
    "head": "patted your head",
    "neck": "tickled your neck",
    "belly": "rubbed your belly",
    "arm": "poked your arm",
    "left_arm": "poked your left arm",
    "right_arm": "poked your right arm",
    "left_shoulder": "poked your left shoulder",
    "right_shoulder": "poked your right shoulder",
    "left_hand": "touched your left hand",
    "right_hand": "touched your right hand",
    "left_waist": "touched the left side of your waist",
    "right_waist": "touched the right side of your waist",
}

_HOLD_ACTIONS = {
    "chest": "held their hand over your chest",
    "left_breast": "touched your left breast",
    "right_breast": "touched your right breast",
    "lips": "gently brushed their finger across your lips",
    "left_cheek": "caressed your left cheek",
    "right_cheek": "caressed your right cheek",
    "head": "stroked your head",
    "left_arm": "held your left arm",
    "right_arm": "held your right arm",
    "neck": "caressed your neck",
    "belly": "rubbed your belly",
    "left_shoulder": "massaged your left shoulder",
    "right_shoulder": "massaged your right shoulder",
    "left_hand": "held your left hand",
    "right_hand": "held your right hand",
    "left_waist": "held the left side of your waist",
    "right_waist": "held the right side of your waist",
}
_BREAST_SPOTS = {"left_breast", "right_breast"}
_CHEST_SPOTS = _BREAST_SPOTS | {"chest"}

_generation = ThreadPoolExecutor(GENERATION_WORKERS, thread_name_prefix="touch")
_flight_lock = Lock()
_queues = {}
_touch_numbers = count(1)


class Superseded(Exception):
    """The conversation changed before the reaction could be saved."""


class TouchUnavailable(Exception):
    pass


@dataclass
class TouchLog:
    number: int = field(default_factory=lambda: next(_touch_numbers))
    started: float = field(default_factory=time.monotonic)

    def __call__(self, event, **fields):
        metadata = " ".join(f"{key}={value}" for key, value in fields.items())
        print(f"[Touch] #{self.number} {event}" + (f" {metadata}" if metadata else ""))

    def received(self, bursts, *, joined=False, queued=False, interrupted=False):
        self("received", spot=",".join(b.spot for b in bursts), joined=joined, queued=queued,
             interrupted=interrupted)


def _setting_path():
    return Path(store.PATH_TO_MEMORY).resolve().with_name(_SETTING_FILE)


def load_mode():
    try:
        value = _setting_path().read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return NATURAL
    return value if value in MODES else NATURAL


def save_mode(value):
    if value not in MODES:
        raise ValueError("Unknown touch reaction mode")
    path = _setting_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temp:
            temp_path = Path(temp.name)
            temp.write(value + "\n")
        os.replace(temp_path, path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return value


@dataclass(frozen=True)
class Burst:
    spot: str
    count: int
    elapsed_ms: int
    since_ms: int | None
    hold_ms: int | None = None


@dataclass(frozen=True)
class TouchRequest:
    bursts: tuple[Burst, ...]
    busy_taps: int
    after_user_id: int
    chest_burst: Burst | None = None
    interrupted: bool = False


@dataclass
class _PendingReaction:
    bursts: list[Burst]
    busy_taps: int
    after_user_id: int
    job: reply_jobs.Job
    retry_id: str | None = None
    interrupted: bool = False
    anchor_id: int = 0
    touched_at: float = 0.0
    accepting: bool = True
    ready: Event = field(default_factory=Event)
    turn_ready: Event = field(default_factory=Event)
    generated: Event = field(default_factory=Event)
    result: Future = field(default_factory=Future)
    cancel_listeners: list = field(default_factory=list)


def _bounded_int(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError("Invalid touch burst")
    return value


def _validate_spot_burst(data):
    if not isinstance(data, dict):
        raise ValueError("Invalid touch burst")
    spot = data.get("spot")
    if not isinstance(spot, str):
        raise ValueError("Unknown touch spot")
    menu_item = touch_menu.item_for_spot(spot)
    if spot not in _SPOT_ACTIONS and menu_item is None:
        raise ValueError("Unknown touch spot")
    count = _bounded_int(data.get("count"), 1, MAX_BURST_TAPS)
    elapsed = _bounded_int(data.get("elapsed_ms"), 0, MAX_BURST_MS)
    if count == 1 and elapsed != 0:
        raise ValueError("Invalid touch burst")
    since = data.get("since_ms")
    hold = data.get("hold_ms")
    if hold is not None:
        if spot not in _HOLD_ACTIONS and menu_item is None:
            raise ValueError("This spot cannot be held")
        hold = _bounded_int(hold, 1, MAX_HOLD_MS)
    return Burst(spot, count, elapsed, None if since is None else _bounded_int(since, 0, MAX_SINCE_MS), hold)


def validate_burst(data):
    if not isinstance(data, dict):
        raise ValueError("Invalid touch burst")
    bursts = data.get("bursts", [data])
    if not isinstance(bursts, list) or not 1 <= len(bursts) <= MAX_BURSTS_PER_REACTION:
        raise ValueError("Invalid touch burst count")
    validated = tuple(_validate_spot_burst(burst) for burst in bursts)
    chest = data.get("chest_burst")
    if chest is not None:
        chest = _validate_spot_burst(chest)
        if chest.spot != "chest" or not any(b.spot in _CHEST_SPOTS for b in validated):
            raise ValueError("Invalid chest burst")
    return TouchRequest(
        validated,
        _bounded_int(data.get("busy_taps", 0), 0, MAX_BUSY_TAPS),
        _bounded_int(data.get("after_user_id"), 0, _MAX_PAGE_ID),
        chest,
        interrupted=data.get("interrupted") is True,
    )


def has_menu_item(request):
    return any(touch_menu.item_for_spot(b.spot) is not None for b in request.bursts)


def _natural_bursts(request):
    bursts = request.bursts
    menu_items = [touch_menu.item_for_spot(b.spot) for b in bursts]
    floor = max((item.min_trust for item in menu_items if item is not None), default=None)
    needs_intimate_trust = request.chest_burst is not None or any(
        b.spot in _BREAST_SPOTS or (b.spot == "lips" and b.hold_ms is not None) for b in bursts
    )
    if floor is None and not needs_intimate_trust:
        return bursts
    trust = stats.load_stat("trust")
    if floor is not None and trust < floor:
        raise touch_menu.LockedMenuItem("Unknown touch spot")
    if not needs_intimate_trust or trust >= INTIMATE_TRUST_MIN:
        return bursts

    chest = request.chest_burst
    chest_spots = [b for b in bursts if b.spot in _CHEST_SPOTS]
    if chest is None and chest_spots:
        # Per-spot data alone gives spans, but no offsets between them.
        first, *rest = chest_spots
        count = first.count + sum(b.count - (b.hold_ms is not None) for b in rest)
        chest = replace(first, spot="chest", count=min(MAX_BURST_TAPS, count),
                        elapsed_ms=max(b.elapsed_ms for b in chest_spots),
                        hold_ms=max(b.hold_ms or 0 for b in chest_spots) or None)

    normalized = []
    for burst in bursts:
        if burst.spot in _CHEST_SPOTS:
            if chest is not None:
                normalized.append(chest)
                chest = None
        else:
            normalized.append(replace(burst, hold_ms=None) if burst.spot == "lips" else burst)
    return tuple(normalized)


def legacy_spot(interaction_id):
    if interaction_id == LEGACY_ARM_ID:
        return "arm"
    return next((spot for spot, value in RECORDED_BY_SPOT.items() if value == interaction_id), None)


def _event(bursts, busy_taps, interrupted=False):
    lines = []
    for burst in bursts:
        action = _action(burst)
        detail = f" ({burst.count} taps over {burst.elapsed_ms} ms)" if burst.count > 1 else ""
        since = "unknown" if burst.since_ms is None else f"{burst.since_ms / 1000:g} seconds"
        lines.append(f"The user {action}{detail}. Time since previous touch on this spot: {since}.")
    if busy_taps:
        lines.append(f"Earlier interruption: {busy_taps} taps while you were speaking. "
                     "Those were separate from the current burst, and their pace is unknown.")
    if interrupted:
        lines.append("This touch interrupted you while you were still speaking.")
    lines.append(f"Local time: {datetime.now().astimezone():%H:%M}.")
    return action_lines.touch_note("\n".join(lines))


def _action(burst):
    item = touch_menu.item_for_spot(burst.spot)
    if burst.hold_ms:
        action = item.hold_action if item else _HOLD_ACTIONS[burst.spot]
        return f"{action} for {round(burst.hold_ms / 1000, 1):g} seconds"
    return item.quick_action if item else _SPOT_ACTIONS[burst.spot]


def _compact_event(bursts):
    return action_lines.touch_note(" ".join(
        f"the user {_action(burst)}"
        + (f" ({burst.count} times)" if burst.count > 1 else "") + "."
        for burst in bursts
    ))


def _touch_detail(bursts):
    return [{"spot": b.spot, "count": b.count, "hold_ms": b.hold_ms} for b in bursts]


def _save(conversation_id, bursts, display, japanese, *, audio=None,
          after_user_id=None, deadline=None, retry_id=None):
    spot = bursts[0].spot
    detail = _touch_detail(bursts)
    def save_pair():
        ids = store.append_touch_reaction(
            conversation_id, spot, _compact_event(bursts), display, japanese, detail=detail, audio=audio,
            after_user_id=after_user_id, deadline=deadline, retry_id=retry_id,
        )
        if ids is None:
            raise Superseded("conversation changed before save")
        return ids

    # An expired translation still leaves a complete Japanese line. Save it
    # under the cancellation lock, with the ordinary SQLite write timeout.
    ids = reply_jobs.commit(save_pair, allow_expired=not display)
    event_id, response_id = ids
    if any(burst.spot == "head" for burst in bursts):
        try:
            stats.adjust_stat("trust", HEAD_TRUST_DELTA)
        except reply_jobs.Cancelled:
            raise
        except Exception as exc:
            # The conversation has already committed. A stats file I/O
            # failure must not turn a saved reaction into an apparent failure.
            reply_jobs.trace("trust update failed", error_type=type(exc).__name__)
    return {"response": display or japanese, "japanese": japanese, "audio_url": audio,
            "event_id": event_id, "response_id": response_id, "conversation_id": conversation_id,
            "touch_detail": detail, **({"translation_failed": True} if not display else {})}


def has_recording(spot):
    return spot in RECORDED_BY_SPOT


def recorded_reaction(conversation_id, spot, *, after_user_id=None, burst=None, retry_id=None):
    variant = random.choice(INTERACTION_RESPONSES[RECORDED_BY_SPOT[spot]])
    japanese = variant["japanese"]
    accepted = (burst,) if burst is not None else (Burst(spot, 1, 0, None),)
    with _flight_lock if retry_id else nullcontext():
        if retry_id and _retrying(conversation_id, retry_id):
            raise Superseded("retry already running")
        return _save(conversation_id, accepted, display_lang.fixed(variant["text"], japanese),
                     japanese, audio=variant["audio_url"], after_user_id=after_user_id, retry_id=retry_id)


def _generate(conversation_id, pending, deadline, *, client=None):
    if time.monotonic() >= deadline:
        raise TimeoutError("Touch reaction expired")
    if not store.conversation_exists(conversation_id):
        raise Superseded("conversation deleted")
    if store.latest_user_message_id(conversation_id) != pending.after_user_id:
        raise Superseded("newer user message")

    def read_event(planned_revision=None):
        with _flight_lock:
            revision = len(pending.bursts)
            if revision == planned_revision:
                # The prompt fits and includes every accepted burst. From
                # here on, new touches belong to the next model request.
                pending.accepting = False
                return None
            bursts, busy, interrupted = tuple(pending.bursts), pending.busy_taps, pending.interrupted
        return revision, _event(bursts, busy, interrupted)

    if client is not None:
        return chat.generate_touch_pack(conversation_id, read_event, deadline, BLOCK_RETRIES, client=client)
    return chat.generate_touch_pack(conversation_id, read_event, deadline, BLOCK_RETRIES)


def _record_outcome(conversation_id, pending, outcome):
    request = {"bursts": [asdict(b) for b in pending.bursts], "busy_taps": pending.busy_taps,
               "after_user_id": pending.after_user_id, "interrupted": pending.interrupted,
               "anchor_id": pending.anchor_id, "touched_at": pending.touched_at}
    store.mark_touch_outcome(conversation_id, pending.retry_id or pending.job.id, outcome,
                             _touch_detail(pending.bursts), request)


def delete_outcome(conversation_id, outcome_id):
    """Remove a failed/cancelled touch bubble; a retry still running for it
    is cancelled first (its late reply is never saved)."""
    with _flight_lock:
        for pending in _retries(conversation_id, outcome_id):
            reply_jobs.cancel(conversation_id, pending.job.id)
        return store.delete_touch_outcome(conversation_id, outcome_id)


def _retries(conversation_id, retry_id):
    return [pending for pending in _queues.get(conversation_id, ())
            if pending.retry_id == retry_id and pending.job.state == "busy"]


def _retrying(conversation_id, retry_id):
    return bool(_retries(conversation_id, retry_id))


def active_touches(conversation_id):
    """Touch reactions still running for a chat, so a reloaded page can show
    them again (bubble, dots, live status, Cancel)."""
    with _flight_lock:
        pending = list(_queues.get(conversation_id, ()))
    jobs = []
    for item in pending:
        progress = reply_jobs.progress_fields(item.job)
        if item.job.state != "busy" or not progress.get("job_id"):
            continue
        with _flight_lock:
            detail = _touch_detail(item.bursts)
        jobs.append({**progress, "detail": detail, "retry_id": item.retry_id})
    return jobs


def natural_reaction(conversation_id, request, *, on_accepted=None, on_status=None, on_cancel=None, trace=None,
                     retry_id=None, model_available=True):
    trace = trace or TouchLog()
    bursts = _natural_bursts(request)
    typed = reply_jobs.current(conversation_id) if on_status is not None else None
    if typed is not None and not typed.recovery:
        typed = None
    saved = store.load_touch_retry(conversation_id, retry_id) if retry_id else None
    # Where the touch happened (a retry keeps its bubble's place).
    anchor_id = ((saved.get("anchor_id") or saved.get("after_user_id") or 0) if saved
                 else store.latest_message_id(conversation_id))
    with _flight_lock:
        if retry_id and (_retrying(conversation_id, retry_id) or saved is None):
            trace.received(bursts, interrupted=request.interrupted)
            raise Superseded("retry already used")
        queue = _queues.setdefault(conversation_id, deque())
        current = queue[-1] if queue else None
        with current.job.lock if current else nullcontext():
            joined = (current is not None and current.accepting
                      and retry_id is None and current.retry_id is None and current.job.state == "busy"
                      and current.after_user_id == request.after_user_id
                      and len(current.bursts) + len(bursts) <= MAX_BURSTS_PER_REACTION
                      and current.busy_taps + request.busy_taps <= MAX_BUSY_TAPS)
            # The same lock freezes the whole group's retry payload on cancel.
            if joined:
                pending = current
                pending.bursts.extend(bursts)
                pending.busy_taps += request.busy_taps
                pending.interrupted |= request.interrupted
            else:
                # "queued" only when it really waits behind another reply.
                waiting = bool(queue) or (typed is not None and typed.state == "busy")
                job = reply_jobs.Job(conversation_id, None, None, recovery=True,
                                     status=("queued" if waiting else "thinking", ""))
                pending = _PendingReaction(list(bursts), request.busy_taps, request.after_user_id,
                                           job, retry_id, interrupted=request.interrupted,
                                           anchor_id=anchor_id,
                                           touched_at=(saved or {}).get("touched_at") or time.time())
                queue.append(pending)
                if len(queue) == 1:
                    pending.ready.set()

                def wake_cancelled():
                    pending.ready.set()
                    pending.turn_ready.set()
                    pending.generated.set()
                    if pending.job.interrupt_model:
                        for notify in pending.cancel_listeners:
                            notify()
                reply_jobs.cancellable(job, lambda state: _record_outcome(conversation_id, pending, state),
                                       wake_cancelled)
            job = pending.job
            trace.received(bursts, joined=joined, queued=queue[0] is not pending
                           or (typed is not None and typed.state == "busy"),
                           interrupted=request.interrupted)
            with job.lock:
                if on_accepted is not None:
                    on_accepted(_touch_detail(bursts), joined, job.id)
                if on_status is not None:
                    job.listen(on_status)
                if on_cancel is not None:
                    if job.state == "cancelled":
                        on_cancel()
                    else:
                        pending.cancel_listeners.append(on_cancel)

    if joined:
        return pending.result.result(), False

    def release(_future=None):
        with _flight_lock:
            queue.remove(pending)
            if queue:
                queue[0].ready.set()
            else:
                del _queues[conversation_id]

    def fail(exc):
        with _flight_lock:
            pending.accepting = False
        try:
            if reply_jobs.fail(job) == "cancelled":
                exc = reply_jobs.Cancelled()
        except Exception as outcome_error:
            exc = outcome_error
        pending.result.set_exception(exc)
        raise exc

    future = None
    with reply_jobs.work(job, trace=trace):
        try:
            pending.ready.wait()
            if typed is not None:
                reply_jobs.wait_until_settled(typed, pending.turn_ready)
            trace("queue wait ended", wait_s=f"{time.monotonic() - trace.started:.2f}")
            reply_jobs.remaining()
            if not model_available:
                raise TouchUnavailable()
            started = time.monotonic()
            client = chat._reply_llm()
            local = chat._is_local(client)
            job.deadline = started + (reply_jobs.REPLY_DEADLINE_S if local else TOUCH_TIMEOUT_S)
            job.interrupt_model = local
            job.publish("thinking")

            if local:
                pack, _ = _generate(conversation_id, pending, job.deadline, client=client)
            else:
                def generate():
                    with reply_jobs.work(job, trace=trace):
                        reply_jobs.remaining()
                        return _generate(conversation_id, pending, job.deadline)

                future = _generation.submit(generate)
                future.add_done_callback(lambda _: pending.generated.set())
                if not pending.generated.wait(reply_jobs.remaining()):
                    raise TimeoutError("Touch reaction timed out")
                pack, _ = future.result()
            translation_failed = local and not pack.assistant_reply_ENG
            if not translation_failed:
                reply_jobs.remaining()
            reply = _save(conversation_id, pending.bursts, pack.assistant_reply_ENG,
                          pack.assistant_reply_JPS, after_user_id=pending.after_user_id,
                          deadline=None if translation_failed else job.deadline, retry_id=retry_id)
            # Her thoughts for the line, carried on the pack from where it was
            # written (thoughts.py); saved before the page hears of it.
            chat.save_pack_thoughts(reply["response_id"], pack, job="touch_reaction")
            chat.start_touch_thought(reply["response_id"], conversation_id, pack)
            trace("saved", duration_s=f"{time.monotonic() - trace.started:.2f}")
            job.publish("preparing_voice")
            pending.result.set_result(reply)
            return reply, True
        except reply_jobs.Cancelled as exc:
            with _flight_lock:
                pending.accepting = False
            pending.result.set_exception(exc)
            raise
        except reply_jobs.Deadline:
            fail(TimeoutError("Touch reaction timed out"))
        except Exception as exc:
            fail(exc)
        finally:
            reply_jobs.finish(job)
            # Cloud work that outlasts its wait cannot save a late result.
            if future is not None and not future.done():
                future.cancel()
            release()
