"""The model's reasoning in the chat ("Show model reasoning", 2026-12-17).

Not to be confused with inner_thoughts.py: her own passing thoughts, in
character ("Show her thoughts").

Many model servers send the model's reasoning next to the reply: the built-in
model and other llama.cpp servers ("reasoning_content", the FULL raw
thinking), OpenRouter ("reasoning" / "reasoning_details", full or a
summary), and Google's native API (a "thought" part, always a SUMMARY -
Google never returns the raw thinking). The app already receives that text;
this module keeps it for the reply it belongs to so the chat page can show it
under her bubble ("Model reasoning" for full thinking, "Reasoning summary" for a
summary), or "She thought it over" when the server only reports that
thinking happened.

Her main reply on Vertex / Gemini goes through Google's own API
(gemini_cache.try_generate_native_reply, MH 2026-12-17); wants_native_reply()
says when a call is that main reply, and Google is asked for its thought
summary whenever that call thinks (wants_native_thoughts).

Rules (MH 2026-12-17):
  * Saving follows the Reasoning setting, not the switch: whatever the model
    thought is kept (reasoning off -> the model does not think -> nothing).
  * The switch "Show model reasoning" (saved on the PC, OFF by default) only
    shows or hides what was kept.
  * No length limit of our own: the model's output-token limit already
    bounds its thinking.
  * The thought text is never sent back to any model (not in the prompt
    history, memory, summaries or chat search) - it is only shown.
  * No model call is added by this module.

How a reply's thoughts are gathered: chat.getResponsePacked /
getResponsePackedVoiceFirst call begin(); every full-prompt call of her main
reply (chat._invoke_prompt under the "reply" job) runs inside reply_call()
and then calls add(); the client notes the answer that won (llm.py
_generate_body -> note_raw, with that attempt's own time); an attempt the
reply code throws away is rolled back (mark/rollback); the code that saves
her reply calls take() and stores the result with the row
(memory.set_message_thoughts), and end() on failure. One reply is written
start to finish in one thread, the same rule the reply's web sources use
(chat._turn).
"""
from __future__ import annotations

import contextvars
import json
import math
import os
import tempfile
import threading
from contextlib import contextmanager
from typing import Any

import call_log
import memory as store

# =============================================================================
#  TUNABLES - every knob of this feature lives in this one block
# =============================================================================

SETTING_FILE = "show_thoughts.json"   # stored next to memory.db
SHOW_DEFAULT = False                  # "Show model reasoning" starts off (2026-12-23: inner_thoughts.py is
                                      # what new users see; a saved choice is kept)
JOIN_SEPARATOR = "\n\n"               # between thoughts of several calls in one reply
LOG_PREFIX = "[Amadeus] Thoughts"     # one privacy-safe line per saved interaction

# =============================================================================

KINDS = ("full", "summary")
_turn = threading.local()
# The main-reply call in progress (see reply_call): a context variable, so it
# follows the request into the client's worker threads.
_call = contextvars.ContextVar("thoughts_reply_call", default=None)


# ---------- the switch ---------------------------------------------------------

def setting_path() -> str:
    """show_thoughts.json next to memory.db (same place as the other switches)."""
    return os.path.join(os.path.dirname(os.path.abspath(store.PATH_TO_MEMORY)), SETTING_FILE)


def is_on() -> bool:
    """Is "Show model reasoning" on? A missing or broken file means the default (off)."""
    try:
        with open(setting_path(), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return SHOW_DEFAULT
    value = data.get("on") if isinstance(data, dict) else None
    return value if isinstance(value, bool) else SHOW_DEFAULT


def save(on) -> dict:
    """Save the switch; returns {"on": bool}. Raises ValueError for a non-bool."""
    if not isinstance(on, bool):
        raise ValueError("Expected a boolean 'on' field")
    path = setting_path()
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    # Written whole, then swapped in: a reader never sees half a file.
    fd, tmp = tempfile.mkstemp(prefix=".show_thoughts.", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"on": on}, fh)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return {"on": is_on()}


# Her messages whose calls go through Google's own API on Vertex / Gemini
# (it returns the thought summary; the OpenAI-style endpoint drops it).
# Touch and attachment reactions too (MH 2026-12-17: "Do 1").
NATIVE_JOBS = frozenset({"reply", "greeting", "touch_reaction", "attach_reaction"})
# Her passing thought and "Ask to see it" (inner_thoughts.py, MH 2026-12-23):
# Google's own API too, but their reasoning is never asked for or kept - it can
# hold a private thought. MH: new calls on Vertex / Gemini use Google's own API,
# not the OpenAI-style endpoint - put a new job in one of these two sets.
NATIVE_QUIET_JOBS = frozenset({"inner_thought", "thought_ask"})
# The jobs of her own message calls (chat._invoke_prompt): their thoughts are
# collected inside an interaction (begin ... take). Triage, captions and the
# like are other jobs and never collected.
MESSAGE_JOBS = frozenset({"other", "reply", "greeting", "touch_reaction", "attach_reaction"})


def wants_native_reply() -> bool:
    """Is this model call one of her messages (inside reply_call), or her
    passing thought? On Vertex / Gemini it goes through Google's own API,
    switch on or off."""
    job = call_log.current_job()
    return job in NATIVE_QUIET_JOBS or (_call.get() is not None and job in NATIVE_JOBS)


def wants_native_thoughts() -> bool:
    """Should a Google call ask for the thought summary (includeThoughts)?
    For her messages, switch on or off (saving follows Reasoning; the
    request only asks when the call thinks at all)."""
    call = _call.get()
    return call is not None and call.collect and call_log.current_job() in NATIVE_JOBS


def is_message_call() -> bool:
    """chat._invoke_prompt: does this call write one of her messages?"""
    return call_log.current_job() in MESSAGE_JOBS


# ---------- reading one model answer -------------------------------------------

def _dig(data: Any, *keys) -> Any:
    for key in keys:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def _count(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value >= 0:
        return value
    return None


def thinking_tokens(message) -> int | None:
    """How many thinking tokens the server reported for this answer, or None."""
    meta = getattr(message, "response_metadata", None) or {}
    usage = getattr(message, "usage_metadata", None) or {}
    extra = getattr(message, "additional_kwargs", None) or {}
    found = None
    for value in (
        _dig(meta, "token_usage", "completion_tokens_details", "reasoning_tokens"),
        _dig(usage, "output_token_details", "reasoning"),
        _dig(extra, "gemini_usage", "thoughtsTokenCount"),
    ):
        count = _count(value)
        if count:
            return count
        if count is not None:
            found = count   # a 0 counts only when no source has more
    return found


def from_message(message) -> dict | None:
    """{"text", "kind", "tokens"} for one model answer, or None when it carries
    neither thought text nor a thinking-token count. Never raises."""
    try:
        extra = getattr(message, "additional_kwargs", None) or {}
        text = extra.get("reasoning")
        text = text.strip() if isinstance(text, str) else ""
        kind = extra.get("reasoning_kind")
        kind = kind if kind in KINDS else "full"
        tokens = thinking_tokens(message)
        if not text and not tokens:
            return None
        return {"text": text or None, "kind": kind if text else None, "tokens": tokens}
    except Exception:  # noqa: BLE001 - showing thoughts must never break a reply
        return None


# ---------- one reply's thoughts -----------------------------------------------

def begin() -> None:
    """One of her messages starts (reply, greeting, touch reaction, ...). Its
    calls are collected in this thread from now until take() / end() (switch
    on or off: the switch only shows or hides them); translations of it are
    kept apart (add_translation)."""
    _turn.active = True
    _turn.parts = []
    _turn.seconds = 0.0
    _turn.translation = []
    _turn.translation_seconds = 0.0
    _turn.fixed = False


def end() -> None:
    """The message failed or was cancelled: forget its thoughts, so a reused
    request thread starts clean."""
    _turn.active = False
    _turn.parts = None
    _turn.seconds = 0.0
    _turn.translation = None
    _turn.translation_seconds = 0.0
    _turn.fixed = False


def active() -> bool:
    """Is a message being collected in this thread?"""
    return bool(getattr(_turn, "active", False))


_LISTS = (("parts", "seconds"), ("translation", "translation_seconds"))


def mark():
    """Where the message's thoughts (and its translation's) stand now (see
    rollback)."""
    point = []
    for name, clock in _LISTS:
        parts = getattr(_turn, name, None)
        point += [len(parts) if parts is not None else 0,
                  float(getattr(_turn, clock, 0.0) or 0.0)]
    return tuple(point)


def _pairs(point):
    """A mark as ((count, seconds), (translation count, seconds)); an old
    two-number mark leaves the translation alone."""
    if len(point) == 2:
        return ((point[0], point[1]), None)
    return ((point[0], point[1]), (point[2], point[3]))


def rollback(point) -> None:
    """The message code threw away what came after `point` (an unusable
    attempt it retries, or a line it replaced): its thoughts go too."""
    try:
        for (name, clock), pair in zip(_LISTS, _pairs(point)):
            parts = getattr(_turn, name, None)
            if parts is None or pair is None:
                continue
            count, seconds = pair
            del parts[count:]
            setattr(_turn, clock, seconds)
    except Exception:  # noqa: BLE001
        pass


def cut(start, end) -> None:
    """Drop only what came between two marks (an attempt in the middle that
    was not used), keeping what came before and after."""
    try:
        for (name, clock), first, last in zip(_LISTS, _pairs(start), _pairs(end)):
            parts = getattr(_turn, name, None)
            if parts is None or first is None or last is None:
                continue
            del parts[first[0]:last[0]]
            setattr(_turn, clock, max(0.0, float(getattr(_turn, clock, 0.0) or 0.0)
                                      - (last[1] - first[1])))
    except Exception:  # noqa: BLE001
        pass


START = (0, 0.0, 0, 0.0)   # a mark before anything was collected


def discard() -> None:
    """The message shown is not the model's (a fixed honest line): keep no
    thoughts, nor its translation's."""
    rollback(START)
    fixed_line()


def fixed_line() -> None:
    """The line shown was written by the app, not the model: it gets no
    "replied instantly" line either (NONE_REPORTED). Until the next begin()."""
    _turn.fixed = True


def shown_line_fixed() -> bool:
    """Was the line of the message last collected in this thread a fixed one?"""
    return bool(getattr(_turn, "fixed", False))


class _ReplyCall:
    """One of her main-reply calls in progress (reply_call)."""
    __slots__ = ("collect", "answer", "seconds")

    def __init__(self, collect: bool):
        self.collect = collect
        self.answer = None
        self.seconds = None


@contextmanager
def reply_call(her_reply: bool):
    """Around one full-prompt call (chat._invoke_prompt). When it belongs to
    her main reply (begin() ran in this thread), the call is marked as such -
    her main reply goes Google's own way (wants_native_reply) - and the
    client's answer is kept (note_raw): her cloud reply form
    turns that answer into the reply fields and drops the reasoning on the
    way. Yields the call (or None for any other call)."""
    # (collect is always True inside a reply now; kept for callers' checks)
    if not her_reply or not getattr(_turn, "active", False):
        yield None
        return
    call = _ReplyCall(getattr(_turn, "parts", None) is not None)
    token = _call.set(call)
    try:
        yield call
    finally:
        _call.reset(token)


def note_raw(result, seconds=None) -> None:
    """llm.py: the attempt that won came back (a ChatResult or a message),
    with how long that attempt itself took. Kept only inside reply_call
    never raises."""
    call = _call.get()
    if call is None or not call.collect:
        return
    try:
        generations = getattr(result, "generations", None)
        message = getattr(generations[0], "message", None) if generations else result
        if message is not None:
            call.answer = message
            if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) \
                    and math.isfinite(seconds) and seconds >= 0:
                call.seconds = float(seconds)
    except Exception:  # noqa: BLE001
        pass


def add(call, reply, seconds: float = 0.0) -> None:
    """One full-prompt call of her reply answered (chat._invoke_prompt): its
    thoughts are read from the client's answer when one was noted, else from
    the reply itself; the time counted is the winning attempt's own time when
    the client reported it. A call without thoughts adds no time. Never raises."""
    parts = getattr(_turn, "parts", None)
    if parts is None or call is None:
        return
    try:
        message = call.answer if call.answer is not None else reply
        if call.seconds is not None:
            seconds = call.seconds
        part = from_message(message)
        if part is None:
            return
        if isinstance(seconds, (int, float)) and math.isfinite(seconds) and seconds > 0:
            _turn.seconds = float(getattr(_turn, "seconds", 0.0) or 0.0) + float(seconds)
        parts.append(part)
    except Exception:  # noqa: BLE001
        pass


def add_translation(reply, seconds: float = 0.0) -> None:
    """A translation of the message being collected answered (chat's
    translation calls): kept apart as "Translation reasoning". Never raises."""
    parts = getattr(_turn, "translation", None)
    if parts is None or not getattr(_turn, "active", False):
        return
    try:
        part = from_message(reply)
        if part is None:
            return
        if isinstance(seconds, (int, float)) and math.isfinite(seconds) and seconds > 0:
            _turn.translation_seconds = float(getattr(_turn, "translation_seconds", 0.0) or 0.0) + float(seconds)
        parts.append(part)
    except Exception:  # noqa: BLE001
        pass


def take_all() -> tuple[dict | None, dict | None]:
    """(her thoughts, the translation's) to save with the message row, each
    None when there is nothing; always ends the collection."""
    translation = _combine(getattr(_turn, "translation", None),
                           float(getattr(_turn, "translation_seconds", 0.0) or 0.0))
    _turn.translation = None
    _turn.translation_seconds = 0.0
    return take(), translation


def take() -> dict | None:
    """The message's own thoughts to save with its row, or None; always ends
    the collection (a translation not taken with take_all is dropped)."""
    parts = getattr(_turn, "parts", None)
    seconds = float(getattr(_turn, "seconds", 0.0) or 0.0)
    _turn.active = False
    _turn.parts = None
    _turn.seconds = 0.0
    _turn.translation = None
    _turn.translation_seconds = 0.0
    return _combine(parts, seconds)


def _combine(parts, seconds: float) -> dict | None:
    if not parts:
        return None
    texts = [p["text"] for p in parts if p.get("text")]
    counts = [p["tokens"] for p in parts if isinstance(p.get("tokens"), int)]
    tokens = sum(counts) if counts else None
    if not texts and not tokens:
        return None
    text = JOIN_SEPARATOR.join(texts) if texts else None
    kind = None
    if text:
        kind = "summary" if any(p.get("kind") == "summary" for p in parts if p.get("text")) else "full"
    return {"text": text, "kind": kind,
            "seconds": round(seconds, 1) if seconds > 0 else None, "tokens": tokens}


# ---------- saving, with one privacy-safe log line ----------------------------

PARTS = ("thoughts", "translation")   # her own thinking / how a translation was thought out


def _log_line(job: str, part: str, entry, message_id, reasoning) -> str | None:
    """One line per interaction for troubleshooting (MH 2026-12-17): fixed
    words, counts and the message id only - never the thought text (users
    send their logs folder when asking for help)."""
    job = "".join(ch for ch in str(job or "other").lower() if ch.isalnum() or ch in "_-") or "other"
    label = job if part == "thoughts" else f"{job}/{part}"
    if not entry:
        level = "".join(ch for ch in str(reasoning or "").lower() if ch.isalnum() or ch in "_-")
        if not level or level == "off":
            return None   # reasoning off: nothing to think, nothing to say
        return f"{LOG_PREFIX}: job={label} none received (think={level})"
    text = entry.get("text") or ""
    tokens = entry.get("tokens")
    seconds = entry.get("seconds")
    return (f"{LOG_PREFIX}: job={label} kind={entry.get('kind') or 'tokens-only'} "
            f"chars={len(text)} tokens={tokens if isinstance(tokens, int) else '-'} "
            f"time={seconds if seconds else '-'}s saved=message {message_id} "
            f"shown={'on' if is_on() else 'off'}")


# Saved when one of her messages ran with Reasoning on but the model reported
# no thinking: the page shows "replied instantly (no thinking reported)"
# (MH 2026-12-18), so a quiet reply is told apart from a message from before
# this feature (nothing saved) and from a broken display.
NONE_REPORTED = {"none": True}


def _reasoning_on(reasoning) -> bool:
    level = "".join(ch for ch in str(reasoning or "").lower() if ch.isalnum() or ch in "_-")
    return bool(level) and level != "off"


def save_for(message_id, entry, *, job: str = "reply", part: str = "thoughts",
             reasoning=None) -> None:
    """Save an interaction's thoughts with its message row and write the log
    line. `reasoning` is the Reasoning level the interaction ran with (the
    "none received" line, and NONE_REPORTED for her own part). Never raises:
    thoughts must never break a reply."""
    try:
        line = _log_line(job, part, entry, message_id, reasoning)
        if not entry and part == "thoughts" and _reasoning_on(reasoning):
            entry = dict(NONE_REPORTED)
        if entry and message_id is not None:
            store.set_message_thoughts(message_id, entry, part=part)
        if line:
            print(line)
    except Exception as exc:  # noqa: BLE001
        print(f"{LOG_PREFIX}: job={job} save failed ({type(exc).__name__}) message {message_id}")


# ---------- what the page gets ------------------------------------------------

def for_ui(entry) -> dict | None:
    """A saved entry, checked and JSON-safe for the page, or None when there is
    nothing to show: {"text": str|None, "kind": "full"|"summary"|None,
    "seconds": float|None, "tokens": int|None}, plus "none": True when she
    ran with Reasoning on and no thinking was reported (NONE_REPORTED)."""
    if not isinstance(entry, dict):
        return None
    text = entry.get("text")
    text = text if isinstance(text, str) and text.strip() else None
    kind = entry.get("kind") if entry.get("kind") in KINDS else None
    if text and kind is None:
        kind = "full"
    seconds = entry.get("seconds")
    seconds = float(seconds) if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) \
        and math.isfinite(seconds) and seconds > 0 else None
    tokens = _count(entry.get("tokens"))
    if not text and not tokens:
        if entry.get("none") is True:
            return {"text": None, "kind": None, "seconds": None, "tokens": None, "none": True}
        return None
    return {"text": text, "kind": kind if text else None, "seconds": seconds, "tokens": tokens}
