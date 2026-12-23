"""What some cloud services must be told before they reuse a prompt they have
already read (MH 2026-12-23). Most do it on their own; these do not, or do it
better with a hint (their own docs, read 2026-12-23):

  * Claude and some Qwen models on OpenRouter: only up to a marked message.
  * Mistral: only for requests that carry the same key.
  * OpenAI and OpenRouter: the same key leads to the server that has the prompt.

Only for her messages and her passing thoughts: those come back with the same
long start. Saving a prompt can cost extra (Claude: a quarter more), which a
one-off helper call would never earn back. Google and local servers need
nothing from here. A service that refuses a hint gets the request once more
without it (send), and no more hints for that model until the app restarts.
"""
from __future__ import annotations

import hashlib
from contextvars import ContextVar
from urllib.parse import urlsplit

import call_log
import reply_jobs
import thoughts

# ============================== TUNABLES =====================================
JOBS = thoughts.NATIVE_JOBS | thoughts.NATIVE_QUIET_JOBS
# OpenRouter models that reuse only what is marked: every one of a maker, or by name.
MARKED_MAKERS = ("anthropic/",)
MARKED_MODELS = frozenset({"qwen/qwen3-max", "qwen/qwen-plus", "qwen/qwen3.6-plus",
                           "qwen/qwen3-coder-plus", "qwen/qwen3-coder-flash"})
MARK = {"type": "ephemeral"}
# The field that carries the key, by server.
KEY_FIELDS = {"openrouter.ai": "session_id", "api.openai.com": "prompt_cache_key",
              "api.mistral.ai": "prompt_cache_key"}
# =============================================================================


_refused = set()                                             # (host, model)
_plain = ContextVar("prompt_cache_plain", default=False)     # the resend without hints


def _place(base_url, model) -> tuple:
    return (urlsplit(base_url or "").hostname or "").lower(), (model or "").lower()


def _status(exc):
    status = getattr(exc, "status_code", None)
    if status is None and isinstance(exc, ValueError) and exc.args and isinstance(exc.args[0], dict):
        status = exc.args[0].get("code")   # an error inside an HTTP 200 (OpenRouter)
    return status


def _maybe_ours(exc, place) -> bool:
    if (_status(exc) not in (400, 422) or place[0] not in KEY_FIELDS or place in _refused
            or call_log.current_job() not in JOBS):
        return False
    text = str(exc).lower()
    if any(name in text for name in (*KEY_FIELDS.values(), "cache_control")):
        return True
    return "reasoning" not in text and "thinking" not in text   # llm.py has its own answer to those


def send(call, base_url: str, model: str):
    """call(), and once more without the hints when they may be what the
    service refused. The first error stands when that does not help."""
    try:
        return call()
    except reply_jobs.Cancelled:
        raise
    except Exception as exc:
        place = _place(base_url, model)
        if not _maybe_ours(exc, place):
            raise
        token = _plain.set(True)
        try:
            result = call()
        except reply_jobs.Cancelled:
            raise
        except Exception as again:
            if _status(again) in (400, 422):
                raise exc
            raise
        finally:
            _plain.reset(token)
        _refused.add(place)
        print(f"[Amadeus] Prompt cache hint refused (HTTP {_status(exc)}): left out from now on")
        return result


def _text(content) -> str:
    if isinstance(content, str):
        return content
    return "".join(part.get("text") or "" for part in content or [] if isinstance(part, dict))


def _marked(message):
    """The message with the mark on its last text; None when it has no text."""
    content = message.get("content")
    parts = [{"type": "text", "text": content}] if isinstance(content, str) else list(content or [])
    for index in range(len(parts) - 1, -1, -1):
        part = parts[index]
        if isinstance(part, dict) and part.get("type") == "text" and (part.get("text") or "").strip():
            parts[index] = {**part, "cache_control": dict(MARK)}
            return {**message, "content": parts}
    return None


def _mark(messages) -> list:
    """Marks the instructions and the last user message that will stand in the
    next request too: the one before her last line. What follows that line
    (the RIGHT NOW note) changes every time and is never worth saving."""
    out = list(messages)
    spots = [0] if out and out[0].get("role") == "system" else []
    line = next((i for i in range(len(out) - 1, -1, -1)
                 if out[i].get("role") == "assistant" and not out[i].get("tool_calls")), 0)
    spots += [i for i in range(line - 1, 0, -1)
              if out[i].get("role") == "user" and _text(out[i].get("content")).strip()][:1]
    for index in spots:
        out[index] = _marked(out[index]) or out[index]
    return out


def prepare(payload: dict, base_url: str, model: str) -> dict:
    """The request with what this service needs; unchanged for all others."""
    try:
        host, name = place = _place(base_url, model)
        field, messages = KEY_FIELDS.get(host), payload.get("messages")
        if not field or _plain.get() or place in _refused or call_log.current_job() not in JOBS or not messages:
            return payload
        out = dict(payload)
        first = messages[0]
        if first.get("role") == "system":
            # Only a fingerprint of her instructions leaves here, no id or name.
            key = "amadeus-" + hashlib.sha256(_text(first.get("content")).encode("utf-8")).hexdigest()[:32]
            out["extra_body"] = {**(payload.get("extra_body") or {}), field: key}
        name = name.split(":")[0]
        if host == "openrouter.ai" and (name.startswith(MARKED_MAKERS) or name in MARKED_MODELS):
            out["messages"] = _mark(messages)
        return out
    except Exception as exc:  # noqa: BLE001 - only the price is at stake
        print(f"[Amadeus] Prompt cache hint skipped ({type(exc).__name__})")
        return payload
