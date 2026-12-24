"""Explicit context caching for Google Vertex AI and Google Gemini API.

Vertex AI's automatic (implicit) prompt cache on the global endpoint hits near
0% on repeated chats. Google's native REST API supports *explicit* context
caching (`cachedContents` + `:generateContent`), which locks Amadeus's stable
prefix (system prompt, earlier conversation turns, and tool declarations) in
server memory for a short TTL so subsequent replies pay ~90% less on cached
input tokens and skip re-reading long histories.

Zero extra Python packages: uses `requests` (already shipped) and reuses
`vertex_auth`'s short-lived Bearer token, `vertex_priority`'s Priority headers,
`cloud_retry`'s 429/503 backoff, `reply_jobs`'s cancellation/deadlines, and
`timing`'s token usage reporting.

Lifecycle:
  * Off by default (explicit caching carries a small per-minute storage fee;
    user opts in from Settings -> Custom Model -> Prompt cache).
  * Turn 1 runs normally (zero extra wait) and warms a cache in the background
    once the reusable prefix reaches MIN_PREFIX_TOKENS.
  * Turn 2+ matches the longest cached prefix by exact SHA-256 hash, sends only
    the new suffix turns + `cachedContent` to native `:generateContent`, and
    silently tops up the TTL via PATCH when nearing expiry (no recreation fee).
  * When the uncached history tail grows past ROLLOVER_TAIL_TOKENS, refreshes
    the cache in the background and deletes the superseded one.
  * Models that do not support explicit caching (e.g. Gemini 4, implicit-only)
    are remembered for the session on first rejection so chat never stalls.
  * Active caches are deleted (best-effort) on toggle off, client reset, or
    process exit so idle storage does not linger.
"""
from __future__ import annotations

import atexit
from dataclasses import dataclass
import hashlib
import json
import os
import re
import threading
import time
from typing import Any

import requests
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

import builtin_llm
import call_log
import google_tier
import memory as store
import reply_jobs
import thoughts
import timing
import vertex_auth
import vertex_priority

# =============================================================================
#  TUNABLES - every knob of this feature lives in this one block
# =============================================================================

FILE_NAME = "gemini_cache.json"          # stored next to memory.db
DEFAULT_ON = False                       # off by default (small storage fee)
DEFAULT_TTL_MINUTES = 30                 # 30m default (recreate = ~90m storage)
TTL_OPTIONS_MINUTES = (15, 30, 60)

# Refresh an active cache's TTL when fewer than this many seconds remain.
REFRESH_WINDOW_S = 10 * 60
# Never use a cache within this many seconds of its expiry timestamp.
EXPIRY_SAFETY_MARGIN_S = 30.0
# Minimum estimated tokens in the reusable prefix before creating a cache.
MIN_PREFIX_TOKENS = 4096
# Roll the cache forward once the uncached complete-exchange tail exceeds this.
ROLLOVER_TAIL_TOKENS = 8192
# Maximum simultaneous live caches kept per backend process (oldest evicted).
MAX_ACTIVE_CACHES = 3

# Greetings can reuse a matching prefix but may lack the reply's web tools.
# Only replies may create or extend explicit caches.
# Background/one-off jobs (summary, trust_feelings, attach_reaction, etc.)
# must never pay cache-creation cost or evict the active reply cache.
WARM_JOBS = frozenset({"reply"})

# HTTP timeouts for control-plane cache calls (never block foreground chat).
CREATE_TIMEOUT_S = 30.0
UPDATE_TIMEOUT_S = 10.0
DELETE_TIMEOUT_S = 5.0
# Wait at least this long before retrying a failed cache creation for one key.
CREATE_RETRY_COOLDOWN_S = 60.0

VERTEX_HOST = "aiplatform.googleapis.com"
GEMINI_HOST = "generativelanguage.googleapis.com"
VERTEX_API_VERSION = "v1beta1"
GEMINI_API_VERSION = "v1beta"
# Her main reply through Google's own API (try_generate_native_reply, MH 2026-12-17):
NATIVE_REPLY_CONNECT_TIMEOUT_S = 10.0    # reaching Google; the read keeps the reply's full time
NATIVE_REPLY_REFUSAL_COOLDOWN_S = 30 * 60  # a model that refused the route skips it this long

# =============================================================================

_VERTEX_BASE_RE = re.compile(
    r"^https://(?P<host>[^/]+)/v1(?:beta1)?/projects/(?P<project>[^/]+)/locations/(?P<region>[^/]+)(?:/|$)",
    re.IGNORECASE,
)
_DATA_URI_RE = re.compile(r"^data:([^;,\s]+);base64,(.+)$", re.DOTALL)
_YOUTUBE_URI_RE = re.compile(r"^https://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]{11}$")
_MEDIA_RESOLUTION_LEVELS = {
    "low": "MEDIA_RESOLUTION_LOW",
    "medium": "MEDIA_RESOLUTION_MEDIUM",
    "high": "MEDIA_RESOLUTION_HIGH",
    "media_resolution_low": "MEDIA_RESOLUTION_LOW",
    "media_resolution_medium": "MEDIA_RESOLUTION_MEDIUM",
    "media_resolution_high": "MEDIA_RESOLUTION_HIGH",
}
_VIDEO_METADATA_KEYS = ("fps", "startOffset", "endOffset")


class GeminiHttpError(RuntimeError):
    """HTTP error raised for retryable cloud statuses (429 / 503) so
    cloud_retry applies its standard backoff and Retry-After handling."""

    def __init__(self, status_code: int, message: str, response=None):
        super().__init__(f"HTTP {status_code}: {message}")
        self.status_code = status_code
        self.response = response


@dataclass(frozen=True)
class EndpointInfo:
    kind: str               # "vertex" or "gemini"
    base_url: str           # original client openai_api_base
    host: str
    short_model: str        # e.g. "gemini-3.8-flash"
    cache_model: str        # resource path for CachedContent.model
    caches_url: str         # POST .../cachedContents
    generate_url: str       # POST ...:generateContent
    api_base: str           # prefix for /{name} PATCH/DELETE
    api_key: str            # Vertex Bearer token or Gemini API key

    @property
    def identity(self) -> tuple[str, str, str]:
        return (self.kind, self.host, self.short_model)

    def resource_url(self, name: str) -> str:
        return f"{self.api_base}/{name.lstrip('/')}"

    def headers(self, *, include_priority: bool = True, tier: str | None = None) -> dict[str, str]:
        hdrs = {"Content-Type": "application/json"}
        if self.kind == "vertex":
            tok = self.api_key
            if not tok:
                try:
                    tok = vertex_auth.token()
                except Exception:
                    tok = ""
            if tok:
                hdrs["Authorization"] = f"Bearer {tok}"
            if include_priority:
                if tier is not None:
                    hdrs.update(google_tier.vertex_headers_for_tier(self.base_url, tier))
                else:
                    hdrs.update(google_tier.vertex_headers(
                        self.base_url, self.short_model, call_log.current_job()))
        else:
            if self.api_key:
                hdrs["x-goog-api-key"] = self.api_key
        return hdrs


@dataclass
class CacheEntry:
    name: str
    endpoint: EndpointInfo
    scope_key: str               # hash(endpoint.identity + system + tools + toolConfig)
    prefix_len: int              # number of Gemini content entries cached
    prefix_hashes: tuple[str, ...]
    token_count: int
    expire_at: float             # time.monotonic() deadline
    ttl_seconds: int
    created_at: float
    last_used_at: float


_lock = threading.Lock()
_caches: dict[str, CacheEntry] = {}         # cache resource name -> CacheEntry
_in_flight: set[str] = set()                # full prefix keys currently creating
_refreshing: set[str] = set()               # cache names currently PATCHing TTL
_cooldowns: dict[str, float] = {}           # full prefix key -> monotonic retry-after
_unsupported_models: set[tuple[str, str]] = set()  # (kind, short_model)
_native_reply_refused: dict[tuple[str, str], float] = {}  # (kind, short_model) -> monotonic retry-after


# ---------- settings persistence --------------------------------------------

def setting_path() -> str:
    """Path to gemini_cache.json next to memory.db."""
    return os.path.join(os.path.dirname(os.path.abspath(store.PATH_TO_MEMORY)),
                        FILE_NAME)


def load_settings() -> dict[str, Any]:
    """Current saved Prompt Cache settings: {"on": bool, "ttl_minutes": int}."""
    on = DEFAULT_ON
    ttl = DEFAULT_TTL_MINUTES
    try:
        with open(setting_path(), encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            if isinstance(data.get("on"), bool):
                on = data["on"]
            raw_ttl = data.get("ttl_minutes")
            if isinstance(raw_ttl, int) and not isinstance(raw_ttl, bool) and raw_ttl in TTL_OPTIONS_MINUTES:
                ttl = raw_ttl
    except (OSError, ValueError):
        pass
    return {"on": on, "ttl_minutes": ttl, "ttl_options": list(TTL_OPTIONS_MINUTES)}


def is_on() -> bool:
    return bool(load_settings()["on"])


def ttl_minutes() -> int:
    return int(load_settings()["ttl_minutes"])


def save_settings(*, on: bool | None = None, ttl_minutes: int | None = None) -> dict[str, Any]:
    """Validate, persist, and return Prompt Cache settings."""
    cur = load_settings()
    next_on = cur["on"] if on is None else on
    next_ttl = cur["ttl_minutes"] if ttl_minutes is None else ttl_minutes
    if not isinstance(next_on, bool):
        raise ValueError("Expected a boolean 'on' field")
    if (not isinstance(next_ttl, int) or isinstance(next_ttl, bool)
            or next_ttl not in TTL_OPTIONS_MINUTES):
        raise ValueError(f"ttl_minutes must be one of {TTL_OPTIONS_MINUTES}")
    path = setting_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"on": next_on, "ttl_minutes": next_ttl}, fh, indent=2)
    if not next_on:
        clear_all(async_delete=True)
    return load_settings()


# ---------- endpoint & eligibility ------------------------------------------

def _clean_short_model(model: str) -> str:
    text = (model or "").strip()
    for prefix in ("publishers/google/models/", "google/", "models/"):
        if text.startswith(prefix):
            text = text[len(prefix):]
    return text.strip()


def _secret_api_key(client) -> str:
    key = getattr(client, "openai_api_key", None)
    if key is None:
        return ""
    if hasattr(key, "get_secret_value"):
        try:
            return (key.get_secret_value() or "").strip()
        except Exception:
            return ""
    return str(key or "").strip()


def parse_endpoint(base_url: str, model: str, api_key: str = "") -> EndpointInfo | None:
    """Resolve an Amadeus OpenAI-compat URL + model into native Gemini/Vertex
    REST endpoints, or None for any non-Google host."""
    url = (base_url or "").strip().rstrip("/")
    short_model = _clean_short_model(model)
    if not url or not short_model:
        return None
    if VERTEX_HOST in url:
        m = _VERTEX_BASE_RE.match(url)
        if not m:
            return None
        host = m.group("host")
        project = m.group("project")
        region = m.group("region")
        api_base = f"https://{host}/{VERTEX_API_VERSION}"
        parent = f"{api_base}/projects/{project}/locations/{region}"
        return EndpointInfo(
            kind="vertex",
            base_url=url,
            host=host,
            short_model=short_model,
            cache_model=f"projects/{project}/locations/{region}/publishers/google/models/{short_model}",
            caches_url=f"{parent}/cachedContents",
            generate_url=f"{parent}/publishers/google/models/{short_model}:generateContent",
            api_base=api_base,
            api_key=(api_key or "").strip(),
        )
    if GEMINI_HOST in url:
        api_base = f"https://{GEMINI_HOST}/{GEMINI_API_VERSION}"
        return EndpointInfo(
            kind="gemini",
            base_url=url,
            host=GEMINI_HOST,
            short_model=short_model,
            cache_model=f"models/{short_model}",
            caches_url=f"{api_base}/cachedContents",
            generate_url=f"{api_base}/models/{short_model}:generateContent",
            api_base=api_base,
            api_key=(api_key or "").strip(),
        )
    return None


def should_handle(client) -> bool:
    """Fast guard: True only when Prompt Cache is ON, the client is NOT the
    built-in local model, and its target host is Vertex AI or Gemini API."""
    if not is_google_client(client):
        return False
    return is_on()


def is_google_client(client) -> bool:
    """True when `client` targets Google Vertex AI or Google Gemini API
    (and is not the built-in local model)."""
    if getattr(client, "_amadeus_builtin", False):
        return False
    base_url = str(getattr(client, "openai_api_base", "") or "")
    return VERTEX_HOST in base_url or GEMINI_HOST in base_url


def has_video_url(messages) -> bool:
    """True if any message in `messages` contains a `video_url` content part."""
    for msg in messages or []:
        content = msg.get("content") if isinstance(msg, dict) else getattr(msg, "content", None)
        if not isinstance(content, list):
            continue
        for part in content:
            if isinstance(part, dict) and part.get("type") == "video_url":
                return True
    return False


# ---------- OpenAI -> native Gemini translation -----------------------------

def _estimate_tokens_text(text: str) -> int:
    """Language-agnostic token estimate (~1 token per 3 UTF-8 bytes).
    Works cleanly across English (~4 chars/tok), Japanese/Chinese (~1 char/tok),
    and other scripts without language-specific rules."""
    if not text:
        return 0
    return max(1, len(text.encode("utf-8")) // 3)


def _estimate_tokens_obj(obj: Any) -> int:
    if obj is None:
        return 0
    if isinstance(obj, str):
        return _estimate_tokens_text(obj)
    if isinstance(obj, dict):
        # Inline binary payloads (images/PDFs/audio) are priced per item/frame,
        # not by base64 string length; count a conservative fixed floor so a
        # single photo does not trick the token threshold.
        if ("inlineData" in obj and isinstance(obj["inlineData"], dict)) or (
                "fileData" in obj and isinstance(obj["fileData"], dict)):
            return 258
        return sum(_estimate_tokens_obj(v) for v in obj.values())
    if isinstance(obj, list):
        return sum(_estimate_tokens_obj(item) for item in obj)
    return 0


def _stable_hash(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _resolve_ref(schema: dict, defs: dict, seen: frozenset[str] = frozenset()) -> dict:
    ref = schema.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/"):
        key = ref.rsplit("/", 1)[-1]
        if key in defs and key not in seen:
            merged = dict(defs[key])
            for k, v in schema.items():
                if k != "$ref":
                    merged[k] = v
            return _clean_schema(merged, defs, seen | {key})
    return schema


def _clean_schema(schema: Any, defs: dict | None = None,
                  seen: frozenset[str] = frozenset()) -> Any:
    """Convert Pydantic/OpenAI JSON Schema into the subset accepted by Vertex
    v1beta1 and Gemini v1beta FunctionDeclaration.parameters."""
    if not isinstance(schema, dict):
        return schema
    if defs is None:
        defs = {}
        for def_key in ("$defs", "definitions"):
            if isinstance(schema.get(def_key), dict):
                defs.update(schema[def_key])
    if "$ref" in schema:
        return _resolve_ref(schema, defs, seen)

    # Flatten nullable unions: anyOf: [{type: X}, {type: "null"}]
    if "anyOf" in schema and isinstance(schema["anyOf"], list):
        non_null = [s for s in schema["anyOf"]
                    if not (isinstance(s, dict) and s.get("type") == "null")]
        has_null = len(non_null) < len(schema["anyOf"])
        if len(non_null) == 1:
            base = _clean_schema(non_null[0], defs, seen)
            if isinstance(base, dict):
                out = dict(base)
                if has_null:
                    out["nullable"] = True
                if "description" in schema and "description" not in out:
                    out["description"] = schema["description"]
                return out

    out: dict[str, Any] = {}
    type_val = schema.get("type")
    if isinstance(type_val, list):
        non_null_types = [t for t in type_val if t != "null"]
        if non_null_types:
            out["type"] = str(non_null_types[0]).upper()
        if "null" in type_val:
            out["nullable"] = True
    elif isinstance(type_val, str):
        out["type"] = type_val.upper()

    if isinstance(schema.get("description"), str):
        out["description"] = schema["description"]
    if isinstance(schema.get("enum"), list):
        out["enum"] = schema["enum"]
    if isinstance(schema.get("nullable"), bool):
        out["nullable"] = schema["nullable"]
    if isinstance(schema.get("properties"), dict):
        out["properties"] = {
            k: _clean_schema(v, defs, seen)
            for k, v in schema["properties"].items()
        }
        if "type" not in out:
            out["type"] = "OBJECT"
    if isinstance(schema.get("required"), list):
        out["required"] = list(schema["required"])
    if "items" in schema:
        out["items"] = _clean_schema(schema["items"], defs, seen)
        if "type" not in out:
            out["type"] = "ARRAY"
    return out


def _convert_tools(payload: dict) -> tuple[list[dict] | None, dict | None]:
    raw_tools = payload.get("tools")
    if not raw_tools:
        return None, None
    decls = []
    for item in raw_tools:
        if not isinstance(item, dict):
            continue
        fn = item.get("function") if item.get("type") == "function" else item
        if not isinstance(fn, dict) or not fn.get("name"):
            continue
        decl: dict[str, Any] = {"name": fn["name"]}
        if fn.get("description"):
            decl["description"] = str(fn["description"])
        params = fn.get("parameters")
        if isinstance(params, dict) and params:
            cleaned = _clean_schema(params)
            if cleaned:
                decl["parameters"] = cleaned
        decls.append(decl)
    if not decls:
        return None, None
    tools = [{"functionDeclarations": decls}]

    tool_choice = payload.get("tool_choice")
    tool_config = None
    if tool_choice == "required":
        tool_config = {"functionCallingConfig": {"mode": "ANY"}}
    elif tool_choice == "none":
        tool_config = {"functionCallingConfig": {"mode": "NONE"}}
    elif isinstance(tool_choice, dict):
        fn_obj = tool_choice.get("function") or {}
        name = fn_obj.get("name") or tool_choice.get("name")
        if isinstance(name, str) and name:
            tool_config = {
                "functionCallingConfig": {
                    "mode": "ANY",
                    "allowedFunctionNames": [name],
                }
            }
    elif tool_choice == "auto":
        tool_config = {"functionCallingConfig": {"mode": "AUTO"}}
    return tools, tool_config


def _convert_content_parts(content: Any, *, endpoint_kind: str = "gemini") -> list[dict] | None:
    """Convert OpenAI message content (str or multimodal part list) to Gemini
    parts. Returns None if an unsupported external URL part is encountered."""
    if content is None:
        return []
    if isinstance(content, str):
        return [{"text": content}] if content else []
    if not isinstance(content, list):
        return [{"text": str(content)}]
    parts: list[dict] = []
    for item in content:
        if isinstance(item, str):
            if item:
                parts.append({"text": item})
            continue
        if not isinstance(item, dict):
            continue
        kind = item.get("type")
        if kind == "text":
            text = item.get("text") or ""
            if text:
                parts.append({"text": text})
        elif kind == "image_url":
            url = (item.get("image_url") or {}).get("url") or ""
            m = _DATA_URI_RE.match(url)
            if not m:
                return None  # external image URL: let OpenAI-compat handle it
            parts.append({"inlineData": {"mimeType": m.group(1), "data": m.group(2)}})
        elif kind == "input_audio":
            audio = item.get("input_audio") or {}
            data = audio.get("data") or ""
            fmt = (audio.get("format") or "wav").strip().lower()
            if not data:
                continue
            mime = fmt if "/" in fmt else f"audio/{fmt}"
            parts.append({"inlineData": {"mimeType": mime, "data": data}})
        elif kind == "file":
            fobj = item.get("file") or {}
            fdata = fobj.get("file_data") or ""
            m = _DATA_URI_RE.match(fdata)
            if not m:
                return None
            parts.append({"inlineData": {"mimeType": m.group(1), "data": m.group(2)}})
        elif kind == "video_url":
            vobj = item.get("video_url") or {}
            vurl = str(vobj.get("url") or "").strip()
            m = _DATA_URI_RE.match(vurl)
            if m:
                vpart: dict[str, Any] = {"inlineData": {"mimeType": m.group(1), "data": m.group(2)}}
            elif _YOUTUBE_URI_RE.match(vurl):
                vpart = {"fileData": {"mimeType": "video/mp4", "fileUri": vurl}}
            else:
                return None
            raw_vmeta = item.get("video_metadata") or getattr(item, "video_metadata", None)
            if isinstance(raw_vmeta, dict):
                vmeta = {k: raw_vmeta[k] for k in _VIDEO_METADATA_KEYS if raw_vmeta.get(k) is not None}
                if vmeta:
                    vpart["videoMetadata"] = vmeta
            raw_res = item.get("media_resolution") or getattr(item, "media_resolution", None)
            if isinstance(raw_res, dict) and raw_res.get("level"):
                vpart["mediaResolution"] = {"level": str(raw_res["level"])}
            elif isinstance(raw_res, str) and raw_res.strip():
                mapped = _MEDIA_RESOLUTION_LEVELS.get(raw_res.strip().lower())
                if mapped:
                    vpart["mediaResolution"] = {"level": mapped}
            proc_mode = item.get("processing_mode") or getattr(item, "processing_mode", None)
            if isinstance(proc_mode, str) and proc_mode.strip().lower() == "agentic":
                if endpoint_kind == "gemini":
                    vpart["mediaProcessing"] = "AGENTIC"
                else:
                    # Vertex AI does not accept Gemini API's mediaProcessing="AGENTIC";
                    # use static low-FPS sampling instead of defaulting to 1.0 FPS.
                    vmeta_out = dict(vpart.get("videoMetadata") or {})
                    vmeta_out.setdefault("fps", 0.25)
                    vpart["videoMetadata"] = vmeta_out
            parts.append(vpart)
        else:
            return None
    return parts


def _convert_messages(raw_messages: list[dict], *, endpoint_kind: str = "gemini") -> tuple[dict | None, list[dict]] | None:
    """Split OpenAI messages into (systemInstruction, gemini_contents).
    Returns None if any message contains an unsupported payload."""
    system_texts: list[str] = []
    contents: list[dict] = []
    call_id_to_name: dict[str, str] = {}
    seen_non_system = False

    for msg in raw_messages or []:
        if not isinstance(msg, dict):
            continue
        role = msg.get("role") or ""
        if role in ("system", "developer") and not seen_non_system:
            content = msg.get("content")
            if isinstance(content, str):
                if content.strip():
                    system_texts.append(content)
            elif isinstance(content, list):
                joined = "\n".join(
                    p.get("text", "") for p in content
                    if isinstance(p, dict) and p.get("type") == "text" and p.get("text")
                )
                if joined.strip():
                    system_texts.append(joined)
            continue

        seen_non_system = True
        if role in ("user", "system", "developer"):
            parts = _convert_content_parts(msg.get("content"), endpoint_kind=endpoint_kind)
            if parts is None:
                return None
            if parts:
                contents.append({"role": "user", "parts": parts})
        elif role == "assistant":
            parts = _convert_content_parts(msg.get("content"), endpoint_kind=endpoint_kind)
            if parts is None:
                return None
            for tc in msg.get("tool_calls") or []:
                if not isinstance(tc, dict):
                    continue
                fn = tc.get("function") or {}
                name = fn.get("name") or ""
                if not name:
                    continue
                if tc.get("id"):
                    call_id_to_name[str(tc["id"])] = name
                raw_args = fn.get("arguments")
                if isinstance(raw_args, str):
                    try:
                        args = json.loads(raw_args) if raw_args.strip() else {}
                    except ValueError:
                        args = {}
                elif isinstance(raw_args, dict):
                    args = raw_args
                else:
                    args = {}
                if not isinstance(args, dict):
                    args = {"value": args}
                fc_obj: dict[str, Any] = {"name": name, "args": args}
                if tc.get("id"):
                    fc_obj["id"] = str(tc["id"])
                parts.append({"functionCall": fc_obj})
            if parts:
                contents.append({"role": "model", "parts": parts})
        elif role == "tool":
            call_id = str(msg.get("tool_call_id") or "")
            name = msg.get("name") or call_id_to_name.get(call_id) or "tool"
            content = msg.get("content")
            if isinstance(content, list):
                text = "\n".join(
                    p.get("text", "") for p in content
                    if isinstance(p, dict) and p.get("type") == "text"
                )
            else:
                text = "" if content is None else str(content)
            fr_obj: dict[str, Any] = {"name": name, "response": {"result": text}}
            if call_id:
                fr_obj["id"] = call_id
            contents.append({"role": "user", "parts": [{"functionResponse": fr_obj}]})
        else:
            return None

    system_instruction = (
        {"parts": [{"text": "\n\n".join(system_texts)}]}
        if system_texts else None
    )
    return system_instruction, contents


def _merge_consecutive_roles(contents: list[dict]) -> list[dict]:
    """Merge adjacent items with the same Gemini role ('user' or 'model') so
    requests strictly alternate roles (e.g. user message + trailing RIGHT NOW
    user note)."""
    merged: list[dict] = []
    for item in contents:
        if merged and merged[-1]["role"] == item["role"]:
            merged[-1] = {
                "role": item["role"],
                "parts": list(merged[-1]["parts"]) + list(item["parts"]),
            }
        else:
            merged.append({"role": item["role"], "parts": list(item["parts"])})
    return merged


def _thinking_level_for(endpoint: EndpointInfo, payload: dict, client) -> str | None:
    effort = payload.get("reasoning_effort")
    if effort is None:
        extra = getattr(client, "extra_body", None) or {}
        if isinstance(extra, dict):
            effort = extra.get("reasoning_effort")
    if not isinstance(effort, str) or not effort.strip():
        return None
    norm = effort.strip().lower()
    if norm in ("high", "medium", "low"):
        return norm.upper()
    if norm in ("minimal", "off"):
        # Vertex and gemini-3.8-flash reject "minimal"; LOW is the lowest valid level.
        if endpoint.kind == "vertex" or "3.8" in endpoint.short_model:
            return "LOW"
        return "MINIMAL"
    return None


def _build_generation_config(endpoint: EndpointInfo, payload: dict, client) -> dict:
    cfg: dict[str, Any] = {}
    max_toks = payload.get("max_tokens") or payload.get("max_completion_tokens")
    if isinstance(max_toks, int) and max_toks > 0:
        cfg["maxOutputTokens"] = max_toks
    if isinstance(payload.get("temperature"), (int, float)):
        cfg["temperature"] = float(payload["temperature"])
    if isinstance(payload.get("top_p"), (int, float)):
        cfg["topP"] = float(payload["top_p"])
    if isinstance(payload.get("presence_penalty"), (int, float)):
        cfg["presencePenalty"] = float(payload["presence_penalty"])
    stop = payload.get("stop")
    if isinstance(stop, str) and stop:
        cfg["stopSequences"] = [stop]
    elif isinstance(stop, list) and stop:
        cfg["stopSequences"] = [str(s) for s in stop if s]
    level = _thinking_level_for(endpoint, payload, client)
    # Thought summaries for her messages (reply, greeting; thoughts.py),
    # whatever the display switch says; every other call keeps asking for none.
    # No thinking level = a model without one, or reasoning stripped after a
    # refusal: no thinkingConfig at all (asking for thoughts there can be refused).
    if level is not None:
        cfg["thinkingConfig"] = {
            "thinkingLevel": level,
            "includeThoughts": thoughts.wants_native_thoughts(),
        }
    return cfg


# ---------- prefix splitting & cache registry -------------------------------

def _cacheable_split_index(merged_contents: list[dict]) -> int:
    """Return the number of leading `merged_contents` items that belong in the
    reusable cache prefix. Always ends on a 'model' turn (or 0 if there is no
    prior model turn yet) and always leaves at least 1 trailing item uncached."""
    if len(merged_contents) < 2:
        return 0
    for idx in range(len(merged_contents) - 2, -1, -1):
        if merged_contents[idx]["role"] == "model":
            return idx + 1
    return 0


def _scope_key(endpoint: EndpointInfo, system_instruction: dict | None,
               tools: list[dict] | None, tool_config: dict | None) -> str:
    return _stable_hash({
        "id": list(endpoint.identity),
        "sys": system_instruction,
        "tools": tools,
        "tool_config": tool_config,
    })


def _find_matching_cache(scope: str, content_hashes: tuple[str, ...]) -> CacheEntry | None:
    """Find the longest still-valid cache whose cached prefix matches the start
    of `content_hashes` while leaving at least 1 uncached turn at the end."""
    now = time.monotonic()
    best: CacheEntry | None = None
    expired: list[str] = []
    with _lock:
        for name, entry in _caches.items():
            if entry.expire_at - EXPIRY_SAFETY_MARGIN_S <= now:
                expired.append(name)
                continue
            if entry.scope_key != scope:
                continue
            plen = entry.prefix_len
            if plen >= len(content_hashes):
                continue  # must leave at least 1 suffix message for generateContent
            if content_hashes[:plen] != entry.prefix_hashes:
                continue
            if best is None or plen > best.prefix_len:
                best = entry
        for name in expired:
            _caches.pop(name, None)
        if best is not None:
            best.last_used_at = now
    return best


def _delete_cache_http(entry: CacheEntry) -> None:
    try:
        requests.delete(
            entry.endpoint.resource_url(entry.name),
            headers=entry.endpoint.headers(include_priority=False),
            timeout=DELETE_TIMEOUT_S,
        )
    except Exception:
        pass


def _evict_entry(name: str, *, delete_remote: bool = False) -> None:
    with _lock:
        entry = _caches.pop(name, None)
    if entry is not None and delete_remote:
        threading.Thread(
            target=_delete_cache_http, args=(entry,), daemon=True,
            name="amadeus-gemini-cache-del",
        ).start()


def clear_all(*, async_delete: bool = False) -> None:
    """Delete all active explicit caches (called on toggle off, client reset,
    or process exit). Best-effort: never raises."""
    with _lock:
        entries = list(_caches.values())
        _caches.clear()
        _in_flight.clear()
        _refreshing.clear()
        _cooldowns.clear()
    if not entries:
        return
    if async_delete:
        def _cleanup():
            for entry in entries:
                _delete_cache_http(entry)
        threading.Thread(target=_cleanup, daemon=True, name="amadeus-gemini-cache-clear").start()
    else:
        for entry in entries:
            _delete_cache_http(entry)


def reset_unsupported_models() -> None:
    """Clear remembered unsupported-model flags (used in tests or provider changes)."""
    with _lock:
        _unsupported_models.clear()
        _native_reply_refused.clear()


def reset_native_reply_refusals() -> None:
    """A new connection or model (llm.reset_llm): try Google's own route again."""
    with _lock:
        _native_reply_refused.clear()


def _is_unsupported_error(status_code: int, body_text: str) -> bool:
    if status_code not in (400, 404, 422, 501):
        return False
    lower = (body_text or "").lower()
    return any(hint in lower for hint in (
        "not supported",
        "unsupported",
        "does not support",
        "caching is not",
        "explicit caching",
        "cachedcontent",
    )) and "minimum" not in lower and "too small" not in lower


def _schedule_refresh_ttl(entry: CacheEntry) -> None:
    with _lock:
        if entry.name in _refreshing or entry.name not in _caches:
            return
        _refreshing.add(entry.name)
    ttl_s = ttl_minutes() * 60

    def _worker():
        try:
            resp = requests.patch(
                entry.endpoint.resource_url(entry.name),
                headers=entry.endpoint.headers(include_priority=False),
                params={"updateMask": "ttl"},
                json={"ttl": f"{ttl_s}s"},
                timeout=UPDATE_TIMEOUT_S,
            )
            if resp.status_code == 200:
                with _lock:
                    cur = _caches.get(entry.name)
                    if cur is not None:
                        cur.expire_at = time.monotonic() + ttl_s
                        cur.ttl_seconds = ttl_s
            elif resp.status_code in (400, 404):
                _evict_entry(entry.name, delete_remote=False)
        except Exception:
            pass
        finally:
            with _lock:
                _refreshing.discard(entry.name)

    threading.Thread(target=_worker, daemon=True, name="amadeus-gemini-cache-ttl").start()


def _schedule_create_cache(
    endpoint: EndpointInfo,
    scope: str,
    system_instruction: dict | None,
    prefix_contents: list[dict],
    prefix_hashes: tuple[str, ...],
    tools: list[dict] | None,
    tool_config: dict | None,
    *,
    replace_name: str | None = None,
) -> bool:
    """Start a background cachedContents.create call if eligible.
    Returns True if a background create was scheduled."""
    model_key = (endpoint.kind, endpoint.short_model)
    full_key = _stable_hash({"scope": scope, "prefix": list(prefix_hashes)})
    now = time.monotonic()

    est_tokens = (
        _estimate_tokens_obj(system_instruction)
        + _estimate_tokens_obj(prefix_contents)
        + _estimate_tokens_obj(tools)
    )
    if est_tokens < MIN_PREFIX_TOKENS:
        return False

    with _lock:
        if model_key in _unsupported_models:
            return False
        if full_key in _in_flight:
            return False
        if _cooldowns.get(full_key, 0.0) > now:
            return False
        # Already cached with this exact prefix?
        for entry in _caches.values():
            if (entry.scope_key == scope
                    and entry.prefix_hashes == prefix_hashes
                    and entry.expire_at - EXPIRY_SAFETY_MARGIN_S > now):
                return False
        _in_flight.add(full_key)

    ttl_m = ttl_minutes()
    ttl_s = ttl_m * 60
    body: dict[str, Any] = {
        "model": endpoint.cache_model,
        "displayName": f"amadeus-{endpoint.short_model}"[:128],
        "ttl": f"{ttl_s}s",
    }
    if system_instruction:
        body["systemInstruction"] = system_instruction
    if prefix_contents:
        body["contents"] = prefix_contents
    if tools:
        body["tools"] = tools
    if tool_config:
        body["toolConfig"] = tool_config

    def _worker():
        to_delete: list[CacheEntry] = []
        try:
            resp = requests.post(
                endpoint.caches_url,
                headers=endpoint.headers(include_priority=False),
                json=body,
                timeout=CREATE_TIMEOUT_S,
            )
            if resp.status_code != 200:
                text = (resp.text or "")[:400]
                if _is_unsupported_error(resp.status_code, text):
                    with _lock:
                        _unsupported_models.add(model_key)
                    print(
                        f"[Amadeus] Prompt cache: {endpoint.short_model} does not support "
                        "explicit caching (uses automatic caching); skipping."
                    )
                else:
                    with _lock:
                        _cooldowns[full_key] = time.monotonic() + CREATE_RETRY_COOLDOWN_S
                    print(
                        f"[Amadeus] Prompt cache create skipped (HTTP {resp.status_code}): "
                        f"{text[:160]}"
                    )
                return

            data = resp.json()
            name = data.get("name")
            if not isinstance(name, str) or not name:
                return
            usage = data.get("usageMetadata") or {}
            toks = int(usage.get("totalTokenCount") or est_tokens)
            created = time.monotonic()
            entry = CacheEntry(
                name=name,
                endpoint=endpoint,
                scope_key=scope,
                prefix_len=len(prefix_hashes),
                prefix_hashes=prefix_hashes,
                token_count=toks,
                expire_at=created + ttl_s,
                ttl_seconds=ttl_s,
                created_at=created,
                last_used_at=created,
            )
            with _lock:
                if not is_on():
                    to_delete.append(entry)
                else:
                    _caches[name] = entry
                    if replace_name and replace_name != name:
                        old = _caches.pop(replace_name, None)
                        if old is not None:
                            to_delete.append(old)
                    while len(_caches) > MAX_ACTIVE_CACHES:
                        oldest_name = min(_caches, key=lambda k: _caches[k].last_used_at)
                        if oldest_name == name:
                            break
                        old = _caches.pop(oldest_name, None)
                        if old is not None:
                            to_delete.append(old)
            if not to_delete or entry not in to_delete:
                print(f"[Amadeus] Prompt cache ready: {toks:,} tokens (TTL {ttl_m} min)")
        except Exception as exc:
            with _lock:
                _cooldowns[full_key] = time.monotonic() + CREATE_RETRY_COOLDOWN_S
            print(f"[Amadeus] Prompt cache create skipped: {type(exc).__name__}")
        finally:
            with _lock:
                _in_flight.discard(full_key)
            for old in to_delete:
                _delete_cache_http(old)

    threading.Thread(target=_worker, daemon=True, name="amadeus-gemini-cache-create").start()
    return True


# ---------- response parsing ------------------------------------------------

def _parse_generate_response(data: dict, endpoint: EndpointInfo) -> ChatResult:
    """Convert native Gemini/Vertex GenerateContentResponse JSON into a
    LangChain ChatResult, recording token usage & Vertex traffic tier."""
    usage = data.get("usageMetadata") or {}
    if isinstance(usage, dict) and ("promptTokenCount" in usage or "cachedContentTokenCount" in usage):
        prompt_toks = int(usage.get("promptTokenCount") or 0)
        cached_toks = int(usage.get("cachedContentTokenCount") or 0)
        cand_toks = int(usage.get("candidatesTokenCount") or 0)
        thought_toks = int(usage.get("thoughtsTokenCount") or 0)
        traffic_type = usage.get("trafficType")
        report: dict[str, Any] = {
            "usage": {
                "prompt_tokens": prompt_toks,
                "completion_tokens": cand_toks + thought_toks,
                "prompt_tokens_details": {"cached_tokens": cached_toks},
            }
        }
        if thought_toks:
            report["usage"]["completion_tokens_details"] = {"reasoning_tokens": thought_toks}
        if isinstance(traffic_type, str) and traffic_type:
            report["usage"]["extra_properties"] = {"google": {"traffic_type": traffic_type}}
        timing.note_server_report(report)
        if endpoint.kind == "vertex" and vertex_priority.is_on() and isinstance(traffic_type, str) and traffic_type:
            if traffic_type == "ON_DEMAND_PRIORITY":
                print("[Amadeus] Vertex tier: priority")
            else:
                print("[Amadeus] Vertex tier: normal (Google was full)")
                reply_jobs.report("standard_lane")

    candidates = data.get("candidates") or []
    if not candidates or not isinstance(candidates[0], dict):
        import llm as llm_mod
        feedback = data.get("promptFeedback")
        raise llm_mod.TouchBlocked(
            ["no candidates"],
            {"promptFeedback": feedback} if feedback else {},
        )
    cand = candidates[0]
    content = cand.get("content") or {}
    parts = content.get("parts") or []
    if not parts:
        import llm as llm_mod
        reason = str(cand.get("finishReason") or "empty")
        raise llm_mod.TouchBlocked([reason], {"candidate": cand})

    text_chunks: list[str] = []
    thought_chunks: list[str] = []
    tool_calls: list[dict] = []

    for idx, part in enumerate(parts):
        if not isinstance(part, dict):
            continue
        if part.get("thought") is True:
            t = part.get("text")
            if isinstance(t, str) and t.strip():
                thought_chunks.append(t.strip())
            continue
        if isinstance(part.get("text"), str):
            text_chunks.append(part["text"])
        fc = part.get("functionCall")
        if isinstance(fc, dict) and fc.get("name"):
            args = fc.get("args")
            if not isinstance(args, dict):
                args = {}
            tool_calls.append({
                "name": str(fc["name"]),
                "args": args,
                "id": str(fc.get("id") or f"call_{idx}"),
            })

    text = builtin_llm.strip_thoughts("".join(text_chunks))
    additional: dict[str, Any] = {}
    if thought_chunks:
        additional["reasoning"] = "\n".join(thought_chunks)
        # Google sends a summary of the hidden thinking, never the raw text.
        additional["reasoning_kind"] = "summary"
    if isinstance(usage, dict) and usage:
        additional["gemini_usage"] = usage

    meta: dict[str, Any] = {}
    finish = _finish_reason(cand.get("finishReason"), bool(tool_calls))
    if finish:
        meta["finish_reason"] = finish
    message = AIMessage(content=text, tool_calls=tool_calls, additional_kwargs=additional,
                        response_metadata=meta)
    return ChatResult(generations=[ChatGeneration(message=message)])


_FINISH_REASONS = {
    "STOP": "stop",
    "MAX_TOKENS": "length",
    "SAFETY": "content_filter",
    "PROHIBITED_CONTENT": "content_filter",
    "BLOCKLIST": "content_filter",
    "SPII": "content_filter",
    "RECITATION": "content_filter",
    "IMAGE_SAFETY": "content_filter",
}


def _finish_reason(reason, has_tool_calls: bool) -> str | None:
    """Google's finishReason in the OpenAI words the reply code checks
    ("length" = cut short, "content_filter" = blocked, "tool_calls")."""
    if not isinstance(reason, str) or not reason:
        return "tool_calls" if has_tool_calls else None
    mapped = _FINISH_REASONS.get(reason.upper(), reason.lower())
    if mapped == "stop" and has_tool_calls:
        return "tool_calls"
    return mapped


# ---------- public hooks called by llm._ThoughtFreeChatOpenAI ---------------

def _has_agentic_field(contents: list[dict]) -> bool:
    for item in contents or []:
        for part in item.get("parts") or []:
            if isinstance(part, dict) and "mediaProcessing" in part:
                return True
    return False


def _downgrade_agentic_to_low_fps(contents: list[dict]) -> list[dict]:
    """Replace mediaProcessing='AGENTIC' with static low-FPS videoMetadata so a
    rejected agentic request does not silently jump to 1.0 FPS."""
    out: list[dict] = []
    for item in contents or []:
        new_parts = []
        for part in item.get("parts") or []:
            if isinstance(part, dict) and "mediaProcessing" in part:
                updated = {k: v for k, v in part.items() if k != "mediaProcessing"}
                vmeta = dict(updated.get("videoMetadata") or {})
                vmeta.setdefault("fps", 0.25)
                updated["videoMetadata"] = vmeta
                new_parts.append(updated)
            else:
                new_parts.append(part)
        out.append({**item, "parts": new_parts})
    return out


def _has_optional_video_fields(contents: list[dict]) -> bool:
    for item in contents or []:
        for part in item.get("parts") or []:
            if isinstance(part, dict) and any(
                k in part for k in ("videoMetadata", "mediaResolution", "mediaProcessing")
            ):
                return True
    return False


def _strip_optional_video_fields(contents: list[dict]) -> list[dict]:
    stripped: list[dict] = []
    for item in contents or []:
        new_parts = []
        for part in item.get("parts") or []:
            if isinstance(part, dict) and any(
                k in part for k in ("videoMetadata", "mediaResolution", "mediaProcessing")
            ):
                new_parts.append({
                    k: v for k, v in part.items()
                    if k not in ("videoMetadata", "mediaResolution", "mediaProcessing")
                })
            else:
                new_parts.append(part)
        stripped.append({**item, "parts": new_parts})
    return stripped


def _prepare_call(client, messages, stop=None, *, ignore_unsupported: bool = False,
                  preserve_video_meta: bool = False, **kwargs):
    """Build native Gemini pieces from LangChain inputs, or None if ineligible."""
    base_url = str(getattr(client, "openai_api_base", "") or "")
    model = str(getattr(client, "model_name", "") or "")
    endpoint = parse_endpoint(base_url, model, _secret_api_key(client))
    if endpoint is None:
        return None
    if not ignore_unsupported and (endpoint.kind, endpoint.short_model) in _unsupported_models:
        return None
    try:
        call_kwargs = dict(kwargs)
        if preserve_video_meta:
            call_kwargs["_preserve_video_meta"] = True
        try:
            payload = client._get_request_payload(messages, stop=stop, **call_kwargs)
        except TypeError:
            call_kwargs.pop("_preserve_video_meta", None)
            payload = client._get_request_payload(messages, stop=stop, **call_kwargs)
    except Exception:
        return None
    if payload.get("stream"):
        return None
    converted = _convert_messages(payload.get("messages") or [], endpoint_kind=endpoint.kind)
    if converted is None:
        return None
    system_instruction, raw_contents = converted
    merged_contents = _merge_consecutive_roles(raw_contents)
    if not merged_contents:
        return None
    tools, tool_config = _convert_tools(payload)
    scope = _scope_key(endpoint, system_instruction, tools, tool_config)
    content_hashes = tuple(_stable_hash(item) for item in merged_contents)
    return {
        "endpoint": endpoint,
        "payload": payload,
        "system_instruction": system_instruction,
        "merged_contents": merged_contents,
        "content_hashes": content_hashes,
        "tools": tools,
        "tool_config": tool_config,
        "scope": scope,
    }


def try_generate(client, messages, stop=None, **kwargs) -> ChatResult | None:
    """If an active explicit cache matches this request's prefix, execute the
    call directly against native Gemini/Vertex `:generateContent` referencing
    `cachedContent`. Returns ChatResult on success, or None to fall back cleanly
    to the normal OpenAI-compatible request.

    Raises reply_jobs.Cancelled on cancellation, GeminiHttpError on 429/503
    (handled by cloud_retry), or llm.TouchBlocked on safety-filtered empty replies.
    """
    prep = _prepare_call(client, messages, stop=stop, preserve_video_meta=True, **kwargs)
    if prep is None:
        return None
    entry = _find_matching_cache(prep["scope"], prep["content_hashes"])
    if entry is None:
        return None

    endpoint: EndpointInfo = prep["endpoint"]
    # Keep the entry's endpoint/token fresh across 45-minute Vertex pass renewals.
    entry.endpoint = endpoint
    suffix = prep["merged_contents"][entry.prefix_len:]
    if not suffix:
        return None

    # Top up TTL in the background when nearing expiry (no recreation fee).
    remaining_ttl = entry.expire_at - time.monotonic()
    if remaining_ttl < REFRESH_WINDOW_S:
        if call_log.current_job() in WARM_JOBS:
            _schedule_refresh_ttl(entry)

    # If the uncached complete-exchange tail has grown large, roll forward in
    # the background and delete this entry once the new cache is ready.
    # Never roll forward on a turn carrying a one-turn video_url payload.
    split_idx = _cacheable_split_index(prep["merged_contents"])
    if call_log.current_job() in WARM_JOBS and split_idx > entry.prefix_len and not has_video_url(messages):
        uncached_history = prep["merged_contents"][entry.prefix_len:split_idx]
        if _estimate_tokens_obj(uncached_history) >= ROLLOVER_TAIL_TOKENS:
            _schedule_create_cache(
                endpoint,
                prep["scope"],
                prep["system_instruction"],
                prep["merged_contents"][:split_idx],
                prep["content_hashes"][:split_idx],
                prep["tools"],
                prep["tool_config"],
                replace_name=entry.name,
            )

    body: dict[str, Any] = {
        "cachedContent": entry.name,
        "contents": suffix,
    }
    gen_cfg = _build_generation_config(endpoint, prep["payload"], client)
    if gen_cfg:
        body["generationConfig"] = gen_cfg

    job_name = call_log.current_job()
    tier = google_tier.tier_for(endpoint.base_url, endpoint.short_model, job_name)
    native_tier = google_tier.native_service_tier(endpoint.base_url, endpoint.short_model, job_name)
    if native_tier:
        body["serviceTier"] = native_tier

    timeout = kwargs.get("timeout", getattr(client, "request_timeout", 120.0))
    if tier == "flex":
        timeout = max(float(timeout or 0.0), google_tier.FLEX_TIMEOUT_S)
    left = reply_jobs.remaining()
    if left is not None:
        timeout = min(timeout, left) if isinstance(timeout, (int, float)) else left
    if not isinstance(timeout, (int, float)) or timeout <= 0:
        timeout = 120.0

    reply_jobs.check_cancelled()
    headers = endpoint.headers(include_priority=True, tier=tier)
    try:
        resp = requests.post(
            endpoint.generate_url,
            headers=headers,
            json=body,
            timeout=timeout,
        )
        if (resp.status_code in (400, 422) and tier != "standard"
                and google_tier.is_tier_rejection(resp.status_code, resp.text)):
            google_tier.note_rejected(endpoint.base_url, endpoint.short_model, tier)
            body.pop("serviceTier", None)
            headers = endpoint.headers(include_priority=False)
            resp = requests.post(
                endpoint.generate_url,
                headers=headers,
                json=body,
                timeout=timeout,
            )
        if resp.status_code == 400 and _has_agentic_field(body["contents"]):
            body = {**body, "contents": _downgrade_agentic_to_low_fps(body["contents"])}
            resp = requests.post(
                endpoint.generate_url,
                headers=headers,
                json=body,
                timeout=timeout,
            )
        if resp.status_code == 400 and _has_optional_video_fields(body["contents"]):
            body = {**body, "contents": _strip_optional_video_fields(body["contents"])}
            resp = requests.post(
                endpoint.generate_url,
                headers=headers,
                json=body,
                timeout=timeout,
            )
    except requests.RequestException as exc:
        reply_jobs.check_cancelled()
        print(f"[Amadeus] Prompt cache call network fallback: {type(exc).__name__}")
        return None

    reply_jobs.check_cancelled()

    if resp.status_code in (429, 503):
        raise GeminiHttpError(resp.status_code, (resp.text or "")[:300], response=resp)

    if resp.status_code != 200:
        # Expired/invalid cache or schema mismatch: evict and fall back cleanly
        # to the standard OpenAI-compatible request without breaking the reply.
        # Avoid evicting a healthy cache when a video-specific 400 occurred.
        print(
            f"[Amadeus] Prompt cache call fallback (HTTP {resp.status_code}){_server_words(resp)}"
        )
        if resp.status_code == 404 or (resp.status_code == 400 and not has_video_url(messages)):
            _evict_entry(entry.name, delete_remote=False)
        return None

    try:
        data = resp.json()
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    return _parse_generate_response(data, endpoint)


def _tool_round_in_flight(payload: dict) -> bool:
    """True when the request carries a tool round: an assistant tool call or
    a tool result anywhere (saved chat history never holds either, and her
    "right now" note is sent as a user message after them, so the whole list
    is checked). Gemini 3+ wants the thoughtSignature of such a functionCall
    sent back, which this converter does not carry - so those calls stay on
    the normal route."""
    for msg in payload.get("messages") or []:
        if not isinstance(msg, dict):
            continue
        if msg.get("role") == "tool" or (msg.get("role") == "assistant" and msg.get("tool_calls")):
            return True
    return False


def _native_reply_skipped(endpoint: "EndpointInfo") -> bool:
    # What a thought was refused is no word on her replies: they may think at another level.
    keys = [endpoint.identity, (*endpoint.identity, "quiet")][:2 if _is_quiet_job() else 1]
    with _lock:
        for key in keys:
            until = _native_reply_refused.get(key)
            if until is not None and time.monotonic() < until:
                return True
            _native_reply_refused.pop(key, None)
        return False


def _is_quiet_job() -> bool:
    return call_log.current_job() in thoughts.NATIVE_QUIET_JOBS


def _server_words(resp) -> str:
    """The server's own words for the log; none around a private thought."""
    return "" if _is_quiet_job() else f": {(resp.text or '')[:160]}"


# A refusal that says the MODEL can't take the native route (not that this
# one request was bad - a picture, a long prompt): only those are remembered.
# A request carrying a picture, video, sound or file is never remembered: its
# error is usually about that attachment ("Unsupported MIME type").
_NATIVE_REFUSAL_HINTS = ("not supported", "unsupported", "does not support",
                         "unknown name", "thinking", "is not available")
_NATIVE_REFUSAL_MEDIA_WORDS = ("mime", "image", "video", "audio", "file", "media")


def _native_refusal_lasts(status_code: int, body_text: str, has_media: bool = False) -> bool:
    if has_media:
        return False
    if status_code == 404:
        return True
    if status_code not in (400, 422, 501):
        return False
    lower = (body_text or "").lower()
    if any(word in lower for word in _NATIVE_REFUSAL_MEDIA_WORDS):
        return False
    return any(hint in lower for hint in _NATIVE_REFUSAL_HINTS)


def _contents_have_media(contents) -> bool:
    for content in contents or ():
        for part in (content or {}).get("parts") or ():
            if isinstance(part, dict) and ("inlineData" in part or "fileData" in part):
                return True
    return False


def _note_native_reply_refused(endpoint: "EndpointInfo") -> None:
    with _lock:
        key = (*endpoint.identity, "quiet") if _is_quiet_job() else endpoint.identity
        _native_reply_refused[key] = (
            time.monotonic() + NATIVE_REPLY_REFUSAL_COOLDOWN_S)


def try_generate_native_reply(client, messages, stop=None, **kwargs) -> ChatResult | None:
    """Her reply or greeting on Vertex / Gemini through Google's own
    `:generateContent` (MH 2026-12-17: the default for her messages,
    thoughts.wants_native_reply). Google's thought summary comes back whenever
    the call thinks (Vertex's OpenAI-style endpoint drops it - live check
    2026-12-16), and Google's own stop reason always does. Returns None - the caller then sends
    today's OpenAI-style request with the time that is left - on anything it
    cannot do cleanly: not a Google host, the built-in model, a tool round or
    a reply format in the request, a network error, a non-200 answer (a model
    that refuses is skipped for a while), unreadable JSON, or an answer with
    no reply in it (empty, blocked, or thoughts only). Raises GeminiHttpError
    on 429/503 (cloud_retry backs off as for any cloud call) and
    reply_jobs.Cancelled on cancellation."""
    if getattr(client, "_amadeus_builtin", False) or not thoughts.wants_native_reply():
        return None
    prep = _prepare_call(client, messages, stop=stop, ignore_unsupported=True, **kwargs)
    if prep is None:
        return None
    if _tool_round_in_flight(prep["payload"]) or prep["payload"].get("response_format"):
        return None
    endpoint: EndpointInfo = prep["endpoint"]
    if not endpoint.short_model.lower().startswith("gemini"):
        return None   # other makers' models hosted by Google: no native route
    if _native_reply_skipped(endpoint):
        return None

    body: dict[str, Any] = {"contents": prep["merged_contents"]}
    if prep["system_instruction"]:
        body["systemInstruction"] = prep["system_instruction"]
    if prep["tools"]:
        body["tools"] = prep["tools"]
    if prep["tool_config"]:
        body["toolConfig"] = prep["tool_config"]
    gen_cfg = _build_generation_config(endpoint, prep["payload"], client)
    if gen_cfg:
        body["generationConfig"] = gen_cfg

    job_name = call_log.current_job()
    tier = google_tier.tier_for(endpoint.base_url, endpoint.short_model, job_name)
    native_tier = google_tier.native_service_tier(endpoint.base_url, endpoint.short_model, job_name)
    if native_tier:
        body["serviceTier"] = native_tier

    timeout = kwargs.get("timeout", getattr(client, "request_timeout", 120.0))
    if tier == "flex":
        timeout = max(float(timeout or 0.0), google_tier.FLEX_TIMEOUT_S)
    left = reply_jobs.remaining()
    if left is not None:
        timeout = min(timeout, left) if isinstance(timeout, (int, float)) else left
    if not isinstance(timeout, (int, float)) or timeout <= 0:
        timeout = 120.0
    # A short limit for reaching Google; the answer itself keeps the reply's
    # full time (live Vertex replies at high reasoning took up to ~130 s).
    timeouts = (min(NATIVE_REPLY_CONNECT_TIMEOUT_S, timeout), timeout)

    reply_jobs.check_cancelled()
    try:
        resp = requests.post(
            endpoint.generate_url,
            headers=endpoint.headers(include_priority=True, tier=tier),
            json=body,
            timeout=timeouts,
        )
        if (resp.status_code in (400, 422) and tier != "standard"
                and google_tier.is_tier_rejection(resp.status_code, resp.text)):
            google_tier.note_rejected(endpoint.base_url, endpoint.short_model, tier)
            body.pop("serviceTier", None)
            resp = requests.post(
                endpoint.generate_url,
                headers=endpoint.headers(include_priority=False),
                json=body,
                timeout=timeouts,
            )
    except requests.RequestException as exc:
        reply_jobs.check_cancelled()
        print(f"[Amadeus] Native reply fallback: {type(exc).__name__}")
        return None

    reply_jobs.check_cancelled()

    if resp.status_code in (429, 503):
        raise GeminiHttpError(resp.status_code, (resp.text or "")[:300], response=resp)

    if resp.status_code != 200:
        if _native_refusal_lasts(resp.status_code, resp.text or "",
                                 _contents_have_media(prep["merged_contents"])):
            # The model refuses this route: today's route for a while, so
            # each reply does not pay for a failing try first.
            _note_native_reply_refused(endpoint)
        print(f"[Amadeus] Native reply fallback (HTTP {resp.status_code}){_server_words(resp)}")
        return None

    try:
        data = resp.json()
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    import llm as llm_mod
    try:
        result = _parse_generate_response(data, endpoint)
    except llm_mod.TouchBlocked as exc:
        # Empty or blocked: today's route gets its own try (it raises the
        # same way when the model really refuses).
        print(f"[Amadeus] Native reply fallback (no answer: {exc})")
        return None
    message = result.generations[0].message if result.generations else None
    if message is None or (not (message.content or "").strip() and not message.tool_calls):
        # Thoughts only (cut short while thinking, or blocked after it).
        print("[Amadeus] Native reply fallback (no reply text)")
        return None
    return result


def try_generate_native_flex(client, messages, stop=None, **kwargs) -> ChatResult | None:
    """Execute a Vertex AI Flex call via native `:generateContent`.

    Vertex AI rejects Flex headers on its OpenAI-compatible `/chat/completions`
    endpoint ("Flex API is not supported with chatCompletions API"), but serves
    Flex (`trafficType: ON_DEMAND_FLEX`, ~50% discount) on native `:generateContent`.
    Returns ChatResult on success, or None to fall back to the OpenAI-compat path.
    """
    prep = _prepare_call(client, messages, stop=stop, ignore_unsupported=True, **kwargs)
    if prep is None:
        return None
    endpoint: EndpointInfo = prep["endpoint"]
    if endpoint.kind != "vertex":
        return None
    job_name = call_log.current_job()
    tier = google_tier.tier_for(endpoint.base_url, endpoint.short_model, job_name)
    if tier != "flex":
        return None

    body: dict[str, Any] = {"contents": prep["merged_contents"]}
    if prep["system_instruction"]:
        body["systemInstruction"] = prep["system_instruction"]
    if prep["tools"]:
        body["tools"] = prep["tools"]
    if prep["tool_config"]:
        body["toolConfig"] = prep["tool_config"]
    gen_cfg = _build_generation_config(endpoint, prep["payload"], client)
    if gen_cfg:
        body["generationConfig"] = gen_cfg

    timeout = kwargs.get("timeout", getattr(client, "request_timeout", 120.0))
    timeout = max(float(timeout or 0.0), google_tier.FLEX_TIMEOUT_S)
    left = reply_jobs.remaining()
    if left is not None:
        timeout = min(timeout, left) if isinstance(timeout, (int, float)) else left
    if not isinstance(timeout, (int, float)) or timeout <= 0:
        timeout = google_tier.FLEX_TIMEOUT_S

    reply_jobs.check_cancelled()
    try:
        resp = requests.post(
            endpoint.generate_url,
            headers=endpoint.headers(include_priority=True, tier="flex"),
            json=body,
            timeout=timeout,
        )
        if (resp.status_code in (400, 422)
                and google_tier.is_tier_rejection(resp.status_code, resp.text)):
            google_tier.note_rejected(endpoint.base_url, endpoint.short_model, "flex")
            resp = requests.post(
                endpoint.generate_url,
                headers=endpoint.headers(include_priority=False),
                json=body,
                timeout=timeout,
            )
    except requests.RequestException as exc:
        reply_jobs.check_cancelled()
        print(f"[Amadeus] Vertex native Flex network fallback: {type(exc).__name__}")
        return None

    reply_jobs.check_cancelled()

    if resp.status_code in (429, 503):
        raise GeminiHttpError(resp.status_code, (resp.text or "")[:300], response=resp)

    if resp.status_code != 200:
        print(
            f"[Amadeus] Vertex native Flex fallback (HTTP {resp.status_code}){_server_words(resp)}"
        )
        return None

    try:
        data = resp.json()
    except ValueError:
        return None

    result = _parse_generate_response(data, endpoint)
    if should_handle(client):
        maybe_warm(client, messages, stop=stop, **kwargs)
    return result


def try_generate_native_video(client, messages, stop=None, **kwargs) -> ChatResult | None:
    """Execute a Vertex AI or Google Gemini API call containing a `video_url`
    part (canonical YouTube URL -> `fileData`, or uploaded MP4 data URI ->
    `inlineData`) via native `:generateContent`, even when explicit prompt
    caching and Flex are both OFF.

    Cleanly retries once with plain `fileData`/`inlineData` if a model rejects
    optional `videoMetadata` or `mediaResolution` fields with HTTP 400.
    Returns ChatResult on success, or None to fall back.
    """
    if not is_google_client(client):
        return None
    prep = _prepare_call(
        client, messages, stop=stop, ignore_unsupported=True, preserve_video_meta=True, **kwargs
    )
    if prep is None:
        return None
    endpoint: EndpointInfo = prep["endpoint"]

    body: dict[str, Any] = {"contents": prep["merged_contents"]}
    if prep["system_instruction"]:
        body["systemInstruction"] = prep["system_instruction"]
    if prep["tools"]:
        body["tools"] = prep["tools"]
    if prep["tool_config"]:
        body["toolConfig"] = prep["tool_config"]
    gen_cfg = _build_generation_config(endpoint, prep["payload"], client)
    if gen_cfg:
        body["generationConfig"] = gen_cfg

    job_name = call_log.current_job()
    tier = google_tier.tier_for(endpoint.base_url, endpoint.short_model, job_name)
    native_tier = google_tier.native_service_tier(endpoint.base_url, endpoint.short_model, job_name)
    if native_tier:
        body["serviceTier"] = native_tier

    timeout = kwargs.get("timeout", getattr(client, "request_timeout", 120.0))
    if tier == "flex":
        timeout = max(float(timeout or 0.0), google_tier.FLEX_TIMEOUT_S)
    left = reply_jobs.remaining()
    if left is not None:
        timeout = min(timeout, left) if isinstance(timeout, (int, float)) else left
    if not isinstance(timeout, (int, float)) or timeout <= 0:
        timeout = 120.0

    reply_jobs.check_cancelled()
    headers = endpoint.headers(include_priority=True, tier=tier)
    try:
        resp = requests.post(
            endpoint.generate_url,
            headers=headers,
            json=body,
            timeout=timeout,
        )
        if (resp.status_code in (400, 422) and tier != "standard"
                and google_tier.is_tier_rejection(resp.status_code, resp.text)):
            google_tier.note_rejected(endpoint.base_url, endpoint.short_model, tier)
            body.pop("serviceTier", None)
            headers = endpoint.headers(include_priority=False)
            resp = requests.post(
                endpoint.generate_url,
                headers=headers,
                json=body,
                timeout=timeout,
            )
        if resp.status_code == 400 and _has_agentic_field(body["contents"]):
            # Model rejected mediaProcessing="AGENTIC": downgrade to static low-FPS
            # before falling back all the way to plain fileData/inlineData.
            body = {**body, "contents": _downgrade_agentic_to_low_fps(body["contents"])}
            resp = requests.post(
                endpoint.generate_url,
                headers=headers,
                json=body,
                timeout=timeout,
            )
        if resp.status_code == 400 and _has_optional_video_fields(body["contents"]):
            # Model rejected videoMetadata or mediaResolution: retry once cleanly
            # with plain fileData / inlineData.
            body = {**body, "contents": _strip_optional_video_fields(body["contents"])}
            resp = requests.post(
                endpoint.generate_url,
                headers=headers,
                json=body,
                timeout=timeout,
            )
    except requests.RequestException as exc:
        reply_jobs.check_cancelled()
        print(f"[Amadeus] Native video call network fallback: {type(exc).__name__}")
        return None

    reply_jobs.check_cancelled()

    if resp.status_code in (429, 503):
        raise GeminiHttpError(resp.status_code, (resp.text or "")[:300], response=resp)

    if resp.status_code != 200:
        print(
            f"[Amadeus] Native video call fallback (HTTP {resp.status_code}): "
            f"{(resp.text or '')[:200]}"
        )
        return None

    try:
        data = resp.json()
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    return _parse_generate_response(data, endpoint)


def maybe_warm(client, messages, stop=None, **kwargs) -> bool:
    """After a normal uncached call succeeds, warm an explicit cache in the
    background if the reusable prefix meets MIN_PREFIX_TOKENS."""
    if call_log.current_job() not in WARM_JOBS:
        return False
    if has_video_url(messages):
        return False
    prep = _prepare_call(client, messages, stop=stop, **kwargs)
    if prep is None:
        return False
    split_idx = _cacheable_split_index(prep["merged_contents"])
    prefix_contents = prep["merged_contents"][:split_idx]
    prefix_hashes = prep["content_hashes"][:split_idx]
    return _schedule_create_cache(
        prep["endpoint"],
        prep["scope"],
        prep["system_instruction"],
        prefix_contents,
        prefix_hashes,
        prep["tools"],
        prep["tool_config"],
    )


atexit.register(clear_all)
