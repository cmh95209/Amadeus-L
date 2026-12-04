"""Append-only prompts for servers that reuse only a whole earlier request.

NInfer (Gemma 4) skips re-reading a prompt only up to the END of an earlier
request; it does not resume from the middle (measured 2026-12-03 on
Gemma 4 31B, ~23k prompts): her usual "right now" note after the newest user
message - rebuilt each reply, the old one dropped - re-read everything after
the instructions (5,020 of 23,097 pieces reused, ~6 s), while keeping each
reply's note where it was sent reused 23,070 of 23,112 (0.7 s).

So on such a server her prompt grows only at the end: every reply's note stays
in the chat right after the message it answered, sent again byte for byte.
`apply` rebuilds the fitted request from the newest earlier request ("anchor")
of the same chat whose messages, without their notes, start the new one.
When the old notes outgrow NOTE_BUDGET_TOKENS, the chat changed earlier on
(summary, trimming, edit, regenerate, pictures), or the app restarted, the
request goes out as built (one full read) and a new anchor starts.
"""
import copy
import threading
from collections import OrderedDict

import context_window

# --- TUNABLES ----------------------------------------------------------------
# On/off for servers that need it (today: NInfer, found by /props build_info).
# Off in v3.4.1: NInfer's own fixes and tests are not finished yet.
ENABLED = False
# Old notes kept in her prompt, in pieces; past it she starts afresh (one
# slower reply). Each note is ~1,000-1,500 pieces (time, memories, mood).
NOTE_BUDGET_TOKENS = 16000
# Earlier requests remembered per chat (a reply's calls, asides, greetings).
ANCHORS_PER_CHAT = 4
# Chats remembered at once (the least recent is forgotten first).
CHATS = 8
# The label every "right now" note starts with (chat._RIGHT_NOW_LABEL).
NOTE_LABEL = "RIGHT NOW ("
# -----------------------------------------------------------------------------

_lock = threading.Lock()
_anchors = OrderedDict()   # conversation id -> [(wire, note indices), ...]


def needs_append_only(base_url, model) -> bool:
    """True for a local NInfer server (from its /props build_info)."""
    if not ENABLED or not base_url:
        return False
    try:
        import llm   # late: llm imports this module's neighbours
        if not llm._is_local_host(base_url):
            return False
        props = context_window.local_server_properties(base_url, model, wait=True)
    except Exception:
        return False
    build = (props or {}).get("build_info")
    return isinstance(build, str) and build.lower().startswith("ninfer ")


def _is_note(index, message) -> bool:
    content = message.get("content") if isinstance(message, dict) else None
    return (index > 0 and message.get("role") == "system" and isinstance(content, str)
            and content.startswith(NOTE_LABEL))


def _note_index(wire):
    for index in range(len(wire) - 1, 0, -1):
        if _is_note(index, wire[index]):
            return index
    return None


def _cost(messages, encoding):
    return sum(context_window.message_cost(m, encoding) for m in messages)


def forget(conversation_id=None):
    """Drop the remembered requests (one chat, or all)."""
    with _lock:
        if conversation_id is None:
            _anchors.clear()
        else:
            _anchors.pop(conversation_id, None)


def _remember(conversation_id, wire, notes):
    entry = (copy.deepcopy(wire), tuple(notes))
    chat = _anchors.pop(conversation_id, [])
    chat = [a for a in chat if a[0] != entry[0]] + [entry]
    _anchors[conversation_id] = chat[-ANCHORS_PER_CHAT:]
    while len(_anchors) > CHATS:
        _anchors.popitem(last=False)


def apply(conversation_id, wire, *, ceiling, encoding=None):
    """The request to send: `wire` grown from an earlier request of this chat
    when one starts it, else `wire` itself (and it becomes the new anchor)."""
    j = _note_index(wire)
    if conversation_id is None or j is None:
        return wire
    with _lock:
        for anchor, notes in reversed(_anchors.get(conversation_id, [])):
            core = [m for i, m in enumerate(anchor) if i not in notes]
            n = len(core)
            if n > j or wire[:n] != core:
                continue
            if n == j:
                # Same chat as that request: another call of the same reply.
                # Only the same note continues it (a changed note would
                # repeat the situation twice).
                if anchor[-1] != wire[j]:
                    continue
                return anchor + wire[j + 1:]
            old_notes = [anchor[i] for i in notes]
            if _cost(old_notes, encoding) > NOTE_BUDGET_TOKENS:
                continue
            grown = anchor + wire[n:]
            new_note = len(anchor) + (j - n)
            if ceiling and _cost(grown, encoding) + context_window.REQUEST_FRAMING > ceiling:
                continue
            _remember(conversation_id, grown[:new_note + 1], tuple(notes) + (new_note,))
            return grown
        _remember(conversation_id, wire[:j + 1], (j,))
        return wire
