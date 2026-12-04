# CharacterMemory bridge (Phase 1; the spike sidecar on 127.0.0.1:9870).
#
# Mirrors each persisted conversation turn to the local memory service and
# splices ONE bounded, labeled long-term-memory section into her prompt
# before each reply.
#
# Hard guarantees (test-guarded in tests/test_cm_bridge.py):
# - service down / slow / empty  -> the prompt stays byte-identical to the
#   no-memory baseline (the section is simply not spliced);
# - save is fire-and-forget on a daemon thread: it never raises and never
#   blocks a reply (silent failure, like fireSwitchGreeting on the frontend);
# - stdlib only, no new app dependencies; never touches load_internal_context,
#   the greeting machinery, or the live memory.db.

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

# ============================== TUNABLES =====================================
# The sidecar always binds 127.0.0.1:9870 (launcher child #4). The override
# exists for local testing only.
CM_SIDECAR_URL = os.environ.get(
    "CM_SIDECAR_URL", "http://127.0.0.1:9870").rstrip("/")

# Default section set: everything EXCEPT character_info (lore). The app
# already feeds personality.txt + the character book every turn, so lore in
# the prompt would be ~7KB of duplication (verified 2026-09-30: slim 1524 vs
# full 8326 chars).
CM_MEMORIES = "user_facts,episodic,emotion,user_summary,user_directives"

CM_TIMEOUT_SAVE = 3.0            # bounded worker; the reply path never waits on it
CM_TIMEOUT_CONTEXT = 6.0         # bounded fetch; a slow sidecar degrades to no memory
CM_MAX_CHARS = 3600              # hard cap on the spliced section (custom / cloud)
CM_MAX_CHARS_BUILTIN = 2000      # tighter cap for built-in small context window
CM_SUMMARY_RESERVE_CHARS = 1200  # reserved room for user_summary ahead of optional sections
# =============================================================================

_SECTION_LABEL = (
    "LONG-TERM MEMORY (your recollections from other conversations and from "
    "earlier parts of this conversation no longer shown above - you already "
    "know this, it is not a document to look up; entries are stamped with "
    "when they happened): "
)
_TRUNCATED_NOTE = "\n[Memory section trimmed for length.]"


def _post_json(path: str, payload: dict, timeout: float) -> None:
    req = urllib.request.Request(
        CM_SIDECAR_URL + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        resp.read()


def _post_json_response(path: str, payload: dict, timeout: float) -> dict:
    req = urllib.request.Request(
        CM_SIDECAR_URL + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _get_json(path: str, timeout: float) -> dict:
    with urllib.request.urlopen(CM_SIDECAR_URL + path, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def save_turn(
    chat_id,
    role: str,
    content: str,
    *,
    occurred_at: float | None = None,
    message_id: int | None = None,
) -> None:
    """Fire-and-forget mirror of one persisted turn (silent failure).

    chat_id is the app conversation id - the sidecar maps it 1:1. The user
    row's dialogue and attachment labels come from the caller; the assistant row is the line she actually spoke
    (the japanese column when present), matching the app's prompt-history
    rule. Greeting rows and synthetic interaction events are NOT mirrored
    (they would poison episode extraction).
    """
    text = (content or "").strip()
    if not text or role not in ("user", "assistant"):
        return

    payload: dict = {"chat_id": str(chat_id), "role": role, "content": text}
    if occurred_at is not None:
        payload["occurred_at"] = float(occurred_at)
    if message_id is not None:
        payload["backend_message_id"] = int(message_id)

    def _work() -> None:
        try:
            _post_json("/save", payload, CM_TIMEOUT_SAVE)
        except Exception as e:
            print("[Amadeus] cm-sidecar save skipped "
                  "(memory service unreachable):", repr(e))

    threading.Thread(target=_work, daemon=True,
                     name="cm-sidecar-save").start()


_learning_lock = threading.Lock()
_learning_requests = 0


def learning_requested() -> bool:
    """Track explicit learning requests owned by this backend process."""
    with _learning_lock:
        return _learning_requests > 0


def learn_now(chat_id, min_new: int = 0) -> None:
    """Fire-and-forget: ask the memory service to learn from one chat now
    (cross-tab learn-on-leave) - it skips the chat when fewer than min_new
    messages wait to be learned. Silent failure, never blocks."""
    global _learning_requests

    def _work() -> None:
        global _learning_requests
        try:
            query = urllib.parse.urlencode({"chat_id": str(chat_id),
                                            "min_new": int(min_new)})
            _post_json("/extract?" + query, {}, CM_TIMEOUT_SAVE)
        except Exception as e:
            print("[Amadeus] cm-sidecar learn-now skipped:", repr(e))
        finally:
            with _learning_lock:
                _learning_requests -= 1

    with _learning_lock:
        _learning_requests += 1
    threading.Thread(target=_work, daemon=True, name="cm-sidecar-learn").start()


def _trim_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    if limit <= 0:
        return ""
    cut = text.rfind("\n", 0, limit)
    return text[:cut if cut > 0 else limit] + _TRUNCATED_NOTE


def _render_memory_text(data: dict, max_chars: int) -> str:
    """Render memory sections with user_summary FIRST and reserved room so
    long facts/episodes can never slice off the user's learned profile."""
    sections = data.get("sections")
    if isinstance(sections, dict) and sections:
        summary = (sections.get("user_summary") or "").strip()
        raw_order = data.get("context_order")
        order = (
            [k for k in raw_order if k in sections]
            if isinstance(raw_order, list)
            else list(sections.keys())
        )
        for k in sections:
            if k not in order:
                order.append(k)
        others = [
            (sections[k] or "").strip()
            for k in order
            if k != "user_summary" and (sections.get(k) or "").strip()
        ]
        if summary:
            combined = "\n\n".join([summary, *others]) if others else summary
            if len(combined) <= max_chars:
                return combined
            reserve = min(max_chars, CM_SUMMARY_RESERVE_CHARS)
            if others and len(summary) > reserve and max_chars - len(summary) < 200:
                summary_part = _trim_text(summary, reserve)
                if summary_part.endswith(_TRUNCATED_NOTE):
                    summary_part = summary_part[:-len(_TRUNCATED_NOTE)].rstrip()
            elif len(summary) > max_chars:
                return _trim_text(summary, max_chars)
            else:
                summary_part = summary
            remaining = max_chars - len(summary_part) - 2
            if not others or remaining <= 0:
                return summary_part + (_TRUNCATED_NOTE if others else "")
            rest_joined = "\n\n".join(others)
            if len(rest_joined) <= remaining:
                return summary_part + "\n\n" + rest_joined
            cut = rest_joined.rfind("\n", 0, remaining)
            trimmed_rest = rest_joined[:cut if cut > 0 else remaining]
            return summary_part + "\n\n" + trimmed_rest + _TRUNCATED_NOTE
        joined = "\n\n".join(others)
        return _trim_text(joined, max_chars)
    text = (data.get("context_text") or "").strip()
    return _trim_text(text, max_chars) if text else ""


def _is_timeout_error(exc: Exception) -> bool:
    if isinstance(exc, TimeoutError):
        return True
    reason = getattr(exc, "reason", None)
    return isinstance(reason, TimeoutError) or "timed out" in str(exc).lower()


def _record_meta(meta_out: dict | None, status: str, elapsed_ms: int, data: dict | None = None,
                 chars: int = 0) -> None:
    if meta_out is None:
        return
    meta_out.clear()
    meta_out["status"] = status
    meta_out["elapsed_ms"] = elapsed_ms
    meta_out["chars"] = chars
    if isinstance(data, dict):
        raw_meta = data.get("meta")
        if isinstance(raw_meta, dict) and isinstance(raw_meta.get("sections"), dict):
            meta_out["sections"] = raw_meta["sections"]
        if data.get("embedding_fingerprint") and data.get("query_vector"):
            meta_out["embedding_fingerprint"] = data["embedding_fingerprint"]
            meta_out["query_vector"] = data["query_vector"]
            meta_out["query_embedded_text"] = data.get("query_embedded_text")
            if data.get("caption_embedded_text"):
                meta_out["caption_embedded_text"] = data.get("caption_embedded_text")
                meta_out["caption_weight"] = data.get("caption_weight")
            if data.get("typed_query_vector"):
                meta_out["typed_query_vector"] = data.get("typed_query_vector")


def fetch_memory_block(
    chat_id,
    *,
    query: str | None = None,
    caption_query: str | None = None,
    caption_weight: float | None = None,
    followup_query: str | None = None,
    followup_weight: float | None = None,
    verbatim_since: float | None = None,
    visible_message_ids: tuple[int, ...] | list[int] | None = None,
    max_chars: int | None = None,
    meta_out: dict | None = None,
) -> dict | None:
    """One labeled system section for her prompt, or None = the prompt stays
    byte-identical (service down, error, unknown chat, or nothing learned)."""
    if chat_id is None:
        _record_meta(meta_out, "off", 0)
        return None
    t0 = time.monotonic()
    cap = CM_MAX_CHARS if max_chars is None else int(max_chars)
    cap_query = str(caption_query).strip() if caption_query else ""
    fu_query = str(followup_query).strip() if followup_query else ""
    use_post = (
        query is not None
        or bool(cap_query)
        or bool(fu_query)
        or verbatim_since is not None
        or visible_message_ids is not None
    )

    def _legacy_get() -> dict:
        qs = urllib.parse.urlencode({
            "chat_id": str(chat_id),
            "memories": CM_MEMORIES,
            "exclude_chat_id": str(chat_id),
        })
        return _get_json("/context?" + qs, CM_TIMEOUT_CONTEXT)

    try:
        if use_post:
            payload: dict = {
                "chat_id": str(chat_id),
                "memories": CM_MEMORIES,
                "active_chat_id": str(chat_id),
            }
            if query is not None and str(query).strip():
                payload["query"] = str(query).strip()
            if cap_query:
                payload["caption_query"] = cap_query
                if caption_weight is not None:
                    payload["caption_weight"] = float(caption_weight)
            if fu_query:
                payload["followup_query"] = fu_query
                if followup_weight is not None:
                    payload["followup_weight"] = float(followup_weight)
            if verbatim_since is not None:
                payload["verbatim_since"] = float(verbatim_since)
            if visible_message_ids is not None:
                payload["visible_message_ids"] = [int(i) for i in visible_message_ids]
            if verbatim_since is None and visible_message_ids is None:
                payload["exclude_chat_id"] = str(chat_id)
            try:
                data = _post_json_response("/context", payload, CM_TIMEOUT_CONTEXT)
                if not isinstance(data, dict) or ("context_text" not in data and "sections" not in data):
                    data = _legacy_get()
            except urllib.error.HTTPError as exc:
                if exc.code in (404, 405):
                    data = _legacy_get()
                else:
                    raise
        else:
            data = _legacy_get()
    except Exception as e:
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        status = "timeout" if _is_timeout_error(e) else "down"
        _record_meta(meta_out, status, elapsed_ms)
        print("[Amadeus] cm-sidecar context skipped:", repr(e))
        return None

    elapsed_ms = int((time.monotonic() - t0) * 1000)
    text = _render_memory_text(data, cap)
    if not text:
        note = str(data.get("note") or "").lower()
        raw_status = (data.get("meta") or {}).get("status") if isinstance(data.get("meta"), dict) else None
        if raw_status in ("loading", "busy"):
            status = raw_status
        elif "loading" in note:
            status = "loading"
        elif "busy" in note:
            status = "busy"
        else:
            status = "empty"
        _record_meta(meta_out, status, elapsed_ms, data, chars=0)
        return None
    _record_meta(meta_out, "ok", elapsed_ms, data, chars=len(text))
    return {"role": "system", "content": _SECTION_LABEL + text}
