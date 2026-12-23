"""Google Vertex AI & Gemini API service-tier selection (Standard / Flex / Priority).

Controls per-job inference tiers independently for interactive replies and
background tasks:
  * "standard" (default): normal on-demand capacity and standard rates.
  * "flex": ~50% discount on sheddable capacity (variable latency, longer
    patience, no duplicate stalled-request resends).
  * "priority": higher-priority capacity (fewer 429s, higher rates).

Wire format:
  * Vertex AI (`aiplatform.googleapis.com`):
      X-Vertex-AI-LLM-Request-Type: shared
      X-Vertex-AI-LLM-Shared-Request-Type: flex | priority
  * Gemini Developer API (`generativelanguage.googleapis.com`):
      OpenAI-compat request body: extra_body["service_tier"] = "flex" | "priority"
      Native REST (:generateContent): body["serviceTier"] = "FLEX" | "PRIORITY"

Persisted in git-ignored `backend/data/google_tier.json`. Backwards compatible
with legacy `backend/data/vertex_priority.txt` (`on` migrates cleanly to
priority/priority when `google_tier.json` does not exist yet).
"""
from __future__ import annotations

import json
import os
import threading
from urllib.parse import urlsplit

import memory as store

# =============================================================================
#  TUNABLES - every knob of this feature lives in this one block
# =============================================================================

FILE_NAME = "google_tier.json"
TIERS = ("standard", "flex", "priority")
DEFAULT_REPLIES = "standard"
DEFAULT_BACKGROUND = "flex"

# Generous client timeout for Flex requests (Google recommends 600s+ for Flex queues).
FLEX_TIMEOUT_S = 600.0

VERTEX_HOST = "aiplatform.googleapis.com"
GEMINI_HOST = "generativelanguage.googleapis.com"

# Jobs that run while the user is actively waiting use the "replies" tier;
# invisible/background jobs use the "background" tier.
REPLIES_JOBS = frozenset({
    "reply",
    "inner_thought",
    "thought_ask",
    "greeting",
    "touch_reaction",
    "attach_reaction",
    "translation",
    "web_triage",
    "web_reader",
    "name_reading",
    "settings_test",
    "other",
})
BACKGROUND_JOBS = frozenset({
    "summary",
    "trust_feelings",
    "sidecar_extract",
    "sidecar_profile_refresh",
    "caption",
    "doc_summary",
    "video_watch_memory",
    "voice_backfill",
    "concerns_seed",
})

_VERTEX_HEADERS = {
    "flex": {
        "X-Vertex-AI-LLM-Request-Type": "shared",
        "X-Vertex-AI-LLM-Shared-Request-Type": "flex",
    },
    "priority": {
        "X-Vertex-AI-LLM-Request-Type": "shared",
        "X-Vertex-AI-LLM-Shared-Request-Type": "priority",
    },
}

_TIER_REJECT_KEYS = (
    "service_tier",
    "servicetier",
    "shared-request-type",
    "x-vertex-ai-llm",
    "traffic_type",
)
_TIER_REJECT_MODES = ("flex", "priority")
_TIER_REJECT_WORDS = (
    "unsupported",
    "not supported",
    "invalid",
    "unrecognized",
    "unknown",
    "not available",
    "not enabled",
)
# =============================================================================

_lock = threading.Lock()
# Session-scoped memory of (host, norm_model, tier) rejected with HTTP 400/422.
_rejected: set[tuple[str, str, str]] = set()


def setting_path() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(store.PATH_TO_MEMORY)), FILE_NAME)


def _norm_tier(value, fallback: str = DEFAULT_REPLIES) -> str:
    s = str(value or "").strip().lower()
    return s if s in TIERS else fallback


def _host_kind(base_url: str) -> str:
    host = (urlsplit(str(base_url or "")).hostname or "").lower()
    if VERTEX_HOST in host:
        return "vertex"
    if GEMINI_HOST in host:
        return "gemini"
    return ""


def is_vertex_url(base_url: str) -> bool:
    return _host_kind(base_url) == "vertex"


def _norm_model(model: str) -> str:
    s = str(model or "").strip().lower()
    for prefix in ("google/", "models/"):
        if s.startswith(prefix):
            s = s[len(prefix):]
    return s


def rejected_list() -> list[dict]:
    """Return session-rejected (provider, model, tier) entries for Settings UI."""
    with _lock:
        items = sorted(_rejected)
    return [{"provider": k, "model": m, "tier": t} for (k, m, t) in items]


def load() -> dict:
    """Return {"replies": tier, "background": tier, "options": list(TIERS), "rejected": [...]}."""
    path = setting_path()
    rejected = rejected_list()
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            return {
                "replies": _norm_tier(raw.get("replies"), DEFAULT_REPLIES),
                "background": _norm_tier(raw.get("background"), DEFAULT_BACKGROUND),
                "options": list(TIERS),
                "rejected": rejected,
            }
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError):
        pass
    # Legacy fallback: mirror vertex_priority.txt when google_tier.json is absent
    # (replies stay Priority; background upgrades to Flex 50% off by default).
    try:
        import vertex_priority
        if vertex_priority.is_on():
            return {
                "replies": "priority",
                "background": DEFAULT_BACKGROUND,
                "options": list(TIERS),
                "rejected": rejected,
            }
    except Exception:
        pass
    return {
        "replies": DEFAULT_REPLIES,
        "background": DEFAULT_BACKGROUND,
        "options": list(TIERS),
        "rejected": rejected,
    }


def save(*, replies=None, background=None, sync_legacy: bool = True) -> dict:
    """Persist tier selection atomically and clear session rejections."""
    current = load()
    new_replies = current["replies"]
    new_background = current["background"]
    if replies is not None:
        val = str(replies).strip().lower()
        if val not in TIERS:
            raise ValueError(f"Tier must be one of: {', '.join(TIERS)}")
        new_replies = val
    if background is not None:
        val = str(background).strip().lower()
        if val not in TIERS:
            raise ValueError(f"Tier must be one of: {', '.join(TIERS)}")
        new_background = val

    path = setting_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    payload = {"replies": new_replies, "background": new_background}
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    os.replace(tmp, path)

    if sync_legacy:
        try:
            import vertex_priority
            vertex_priority._write_raw(new_replies == "priority")
        except Exception:
            pass

    clear_rejections()
    return load()


def category_for(job: str | None) -> str:
    clean = str(job or "other").strip().lower()
    return "background" if clean in BACKGROUND_JOBS else "replies"


def tier_for(base_url: str, model: str = "", job: str | None = None) -> str:
    """Effective service tier for this request ("standard", "flex", or "priority")."""
    kind = _host_kind(base_url)
    if not kind:
        return "standard"
    cfg = load()
    tier = cfg[category_for(job)]
    if tier == "standard":
        return "standard"
    key = (kind, _norm_model(model), tier)
    with _lock:
        if key in _rejected:
            return "standard"
    return tier


def vertex_headers_for_tier(base_url: str, tier: str) -> dict:
    if _host_kind(base_url) != "vertex":
        return {}
    headers = _VERTEX_HEADERS.get(str(tier or "").lower())
    return dict(headers) if headers else {}


def vertex_headers(base_url: str, model: str = "", job: str | None = None) -> dict:
    return vertex_headers_for_tier(base_url, tier_for(base_url, model, job))


def gemini_extra_body_for_tier(base_url: str, tier: str) -> dict:
    if _host_kind(base_url) != "gemini":
        return {}
    t = str(tier or "").lower()
    return {"service_tier": t} if t in ("flex", "priority") else {}


def gemini_extra_body(base_url: str, model: str = "", job: str | None = None) -> dict:
    return gemini_extra_body_for_tier(base_url, tier_for(base_url, model, job))


def native_service_tier(base_url: str, model: str = "", job: str | None = None) -> str | None:
    """Native Gemini REST (:generateContent) serviceTier value, or None."""
    if _host_kind(base_url) != "gemini":
        return None
    t = tier_for(base_url, model, job)
    return t.upper() if t in ("flex", "priority") else None


def is_tier_rejection(exc_or_status, text: str = "") -> bool:
    """True when Google returned HTTP 400/422 rejecting the requested tier."""
    if isinstance(exc_or_status, int):
        status = exc_or_status
        body = (text or "").lower()
    else:
        status = getattr(exc_or_status, "status_code", None)
        if status is None:
            code = getattr(exc_or_status, "code", None)
            status = code if isinstance(code, int) else None
        body = (text or str(exc_or_status or "")).lower()
    if status not in (400, 422):
        return False
    if any(k in body for k in _TIER_REJECT_KEYS):
        return True
    return (any(m in body for m in _TIER_REJECT_MODES)
            and any(w in body for w in _TIER_REJECT_WORDS))


def note_rejected(base_url: str, model: str, tier: str) -> None:
    kind = _host_kind(base_url)
    t = str(tier or "").lower()
    if not kind or t not in ("flex", "priority"):
        return
    key = (kind, _norm_model(model), t)
    with _lock:
        already = key in _rejected
        _rejected.add(key)
    if not already:
        print(f"[Amadeus] {kind} rejected {t} tier for {model or 'this model'}; "
              "falling back to standard for this session.")


def clear_rejections() -> None:
    with _lock:
        _rejected.clear()
