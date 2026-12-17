"""Her thoughts in the chat (reasoning display, 2026-12-17).

Many model servers send the model's reasoning next to the reply: the built-in
model and other llama.cpp servers ("reasoning_content", the FULL raw
thinking), OpenRouter ("reasoning" / "reasoning_details", full or a
summary), and Google's native API (a "thought" part, always a SUMMARY -
Google never returns the raw thinking). The app already receives that text;
this module keeps it for the reply it belongs to so the chat page can show it
under her bubble ("Her thoughts" for full thinking, "Reasoning summary" for a
summary), or "She thought it over" when the server only reports that
thinking happened.

Her main reply on Vertex / Gemini goes through Google's own API
(gemini_cache.try_generate_native_reply, MH 2026-12-17); wants_native_reply()
says when a call is that main reply. The switch only decides whether Google
is asked for the thought summary (wants_native_thoughts).

Rules (MH 2026-12-16):
  * The switch "Show her thinking" is saved on the PC and OFF by default.
  * While it is off this module does NOTHING: no collecting, no saving.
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
SHOW_DEFAULT = False                  # "Show her thinking" starts off
MAX_THOUGHT_CHARS = 12000             # longest thought text kept per reply
JOIN_SEPARATOR = "\n\n"               # between thoughts of several calls in one reply
CUT_MARK = "…"                        # appended when the text was cut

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
    """Is "Show her thinking" on? A missing or broken file means the default (off)."""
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


def wants_native_reply() -> bool:
    """Is this model call her main reply (inside reply_call)? Her main reply
    on Vertex / Gemini goes through Google's own API, switch on or off."""
    return _call.get() is not None and call_log.current_job() == "reply"


def wants_native_thoughts() -> bool:
    """Should a Google call ask for the thought summary (includeThoughts)?
    Only for her main reply and only while the switch is on (the collector
    is armed for this reply)."""
    call = _call.get()
    return call is not None and call.collect and call_log.current_job() == "reply"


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
    """Her reply starts. The reply's calls count as her main reply from now
    until take() / end(); the thoughts are collected only while the switch
    is on (otherwise add/take keep nothing)."""
    _turn.active = True
    _turn.parts = [] if is_on() else None
    _turn.seconds = 0.0


def end() -> None:
    """Her reply failed or was cancelled: forget this reply's thoughts, so a
    reused request thread starts clean."""
    _turn.active = False
    _turn.parts = None
    _turn.seconds = 0.0


def mark():
    """Where the reply's thoughts stand now (see rollback)."""
    parts = getattr(_turn, "parts", None)
    return (len(parts) if parts is not None else 0,
            float(getattr(_turn, "seconds", 0.0) or 0.0))


def rollback(point) -> None:
    """The reply code threw away what came after `point` (an unusable
    attempt it retries, or a line it replaced): its thoughts go too."""
    parts = getattr(_turn, "parts", None)
    if parts is None:
        return
    try:
        count, seconds = point
        del parts[count:]
        _turn.seconds = seconds
    except Exception:  # noqa: BLE001
        pass


def cut(start, end) -> None:
    """Drop only what came between two marks (an attempt in the middle that
    was not used), keeping what came before and after."""
    parts = getattr(_turn, "parts", None)
    if parts is None:
        return
    try:
        (start_count, start_seconds), (end_count, end_seconds) = start, end
        del parts[start_count:end_count]
        _turn.seconds = max(0.0, float(getattr(_turn, "seconds", 0.0) or 0.0)
                            - (end_seconds - start_seconds))
    except Exception:  # noqa: BLE001
        pass


def discard() -> None:
    """The reply shown is not the model's (a fixed honest line): keep no thoughts."""
    rollback((0, 0.0))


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
    her main reply goes Google's own way (wants_native_reply) - and, while the
    switch is on, the client's answer is kept (note_raw): her cloud reply form
    turns that answer into the reply fields and drops the reasoning on the
    way. Yields the call (or None for any other call)."""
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
    while the switch is on; never raises."""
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


def take() -> dict | None:
    """The reply's thoughts to save with its row, or None; always ends the turn."""
    parts = getattr(_turn, "parts", None)
    seconds = float(getattr(_turn, "seconds", 0.0) or 0.0)
    _turn.active = False
    _turn.parts = None
    _turn.seconds = 0.0
    if not parts:
        return None
    texts = [p["text"] for p in parts if p.get("text")]
    counts = [p["tokens"] for p in parts if isinstance(p.get("tokens"), int)]
    tokens = sum(counts) if counts else None
    if not texts and not tokens:
        return None
    text = JOIN_SEPARATOR.join(texts) if texts else None
    if text and len(text) > MAX_THOUGHT_CHARS:
        text = text[:MAX_THOUGHT_CHARS].rstrip() + CUT_MARK
    kind = None
    if text:
        kind = "summary" if any(p.get("kind") == "summary" for p in parts if p.get("text")) else "full"
    return {"text": text, "kind": kind,
            "seconds": round(seconds, 1) if seconds > 0 else None, "tokens": tokens}


# ---------- what the page gets ------------------------------------------------

def for_ui(entry) -> dict | None:
    """A saved entry, checked and JSON-safe for the page, or None when there is
    nothing to show: {"text": str|None, "kind": "full"|"summary"|None,
    "seconds": float|None, "tokens": int|None}."""
    if not isinstance(entry, dict):
        return None
    text = entry.get("text")
    text = text[:MAX_THOUGHT_CHARS + len(CUT_MARK)] if isinstance(text, str) and text.strip() else None
    kind = entry.get("kind") if entry.get("kind") in KINDS else None
    if text and kind is None:
        kind = "full"
    seconds = entry.get("seconds")
    seconds = float(seconds) if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) \
        and math.isfinite(seconds) and seconds > 0 else None
    tokens = _count(entry.get("tokens"))
    if not text and not tokens:
        return None
    return {"text": text, "kind": kind if text else None, "seconds": seconds, "tokens": tokens}
