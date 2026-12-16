"""Her thoughts in the chat (reasoning display, 2026-12-17).

Many model servers send the model's reasoning next to the reply: the built-in
model and other llama.cpp servers ("reasoning_content", the FULL raw
thinking), OpenRouter ("reasoning" / "reasoning_details", full or a
summary), and Google's native API (a "thought" part, always a SUMMARY -
Google never returns the raw thinking). The app already receives that text;
this module keeps it for the reply it belongs to so the chat page can show it
under her bubble ("Her thoughts"), or "She thought it over" when the server
only reports that thinking happened (Vertex's OpenAI-style endpoint).

Rules (MH 2026-12-16):
  * The switch "Show her thinking" is saved on the PC and OFF by default.
  * While it is off this module does NOTHING: no collecting, no saving.
  * The thought text is never sent back to any model (not in the prompt
    history, memory, summaries or chat search) - it is only shown.
  * No model call is added or changed by this module.

How a reply's thoughts are gathered: chat.getResponsePacked /
getResponsePackedVoiceFirst call begin(); every full-prompt call of her main
reply (chat._invoke_prompt under the "reply" job) calls add(); the code that
saves her reply calls take() and stores the result with the row
(memory.set_message_thoughts). One reply is written start to finish in one
thread, the same rule the reply's web sources use (chat._turn).
"""
from __future__ import annotations

import contextvars
import json
import os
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
# The model's own answer for the call in progress (see catch_raw): a context
# variable, so it follows the request into the client's worker thread.
_raw = contextvars.ContextVar("thoughts_raw", default=None)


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
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"on": on}, fh)
    return {"on": is_on()}


def wants_native_thoughts() -> bool:
    """Should a Google native call ask for thought summaries (includeThoughts)?
    Only for her main reply and only while the switch is on."""
    return call_log.current_job() == "reply" and is_on()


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
    for value in (
        _dig(meta, "token_usage", "completion_tokens_details", "reasoning_tokens"),
        _dig(usage, "output_token_details", "reasoning"),
        _dig(extra, "gemini_usage", "thoughtsTokenCount"),
    ):
        count = _count(value)
        if count is not None:
            return count
    return None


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
    """A reply starts. Armed only while the switch is on (otherwise add/take do nothing)."""
    _turn.parts = [] if is_on() else None
    _turn.seconds = 0.0


def add(message, seconds: float = 0.0) -> None:
    """One full-prompt call of her reply answered (chat._invoke_prompt). Never raises."""
    parts = getattr(_turn, "parts", None)
    if parts is None:
        return
    try:
        if isinstance(seconds, (int, float)) and seconds > 0:
            _turn.seconds = float(getattr(_turn, "seconds", 0.0) or 0.0) + float(seconds)
        part = from_message(message)
        if part is not None:
            parts.append(part)
    except Exception:  # noqa: BLE001
        pass


@contextmanager
def catch_raw():
    """Around one of her reply calls: yields a list that collects the model's
    own answer(s) (llm.py calls note_raw). Her cloud reply form turns that
    answer into the reply fields and drops the reasoning on the way, so the
    raw answer is read here instead. Does nothing while the collector is not
    armed (switch off): the list stays empty."""
    sink: list = []
    if getattr(_turn, "parts", None) is None:
        yield sink
        return
    token = _raw.set(sink)
    try:
        yield sink
    finally:
        _raw.reset(token)


def note_raw(result) -> None:
    """llm.py: one model answer (a ChatResult or a message) came back.
    Kept only inside catch_raw; never raises."""
    sink = _raw.get()
    if sink is None:
        return
    try:
        generations = getattr(result, "generations", None)
        message = getattr(generations[0], "message", None) if generations else result
        if message is not None:
            sink.append(message)
    except Exception:
        pass


def answer_of(raw: list, reply):
    """The message to read thoughts from: the model's last own answer when
    catch_raw saw one, else the reply itself."""
    return raw[-1] if raw else reply


def take() -> dict | None:
    """The reply's thoughts to save with its row, or None; always ends the turn."""
    parts = getattr(_turn, "parts", None)
    seconds = float(getattr(_turn, "seconds", 0.0) or 0.0)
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
        and seconds > 0 else None
    tokens = _count(entry.get("tokens"))
    if not text and not tokens:
        return None
    return {"text": text, "kind": kind if text else None, "seconds": seconds, "tokens": tokens}
