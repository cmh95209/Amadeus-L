"""Provider limits and per-call budgeting for conversational prompts."""

import functools
import hashlib
import json
import math
import os
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from decimal import Decimal
from urllib.parse import quote, urlsplit

import requests

import local_server_caps
import client_context
import timing
import token_calibration


# TUNABLES
VERBATIM_SHARE = 0.85
SUMMARY_SHARE = 0.15
SUMMARY_MAX_TOKENS = 4096
STEADY_USER_TEXT_TOKENS = 512   # current user text above this size only pressures this turn
SUMMARY_RENDER_STEP = 128       # a summary squeezed below its cap is cut in steps of this size,
                                # so small changes in room keep the same text (prompt reuse)
HISTORY_START_STEP = 3          # a full window drops old exchanges this many at a time, so the
                                # oldest kept line stays put for several replies (prompt reuse)
DEFAULT_TOTAL_CAP_CLOUD = 65536
DEFAULT_TOTAL_CAP_LOCAL = 16384     # a local server that does not report its window
AUTOMATIC_CAP_LOCAL_MAX = 65536     # one that does: its window, up to this (long prompts are
                                    # slow to read on small PCs; a typed cap may go higher)
SMALLEST_USEFUL_CONTEXT = 16384     # her instructions, a little chat and the reply
COMFORTABLE_CONTEXT = 24576         # also room for her profile, memories and recent chat
GUESS_STRETCH_ROOM = 2048           # kept for recent chat when a guessed count fills the allowance
GUESS_STRETCH_MAX = 32000           # the longest such request (a server may cut a longer one silently)
MIN_MARGIN = 256
MARGIN_SHARE = 0.05
VERBATIM_HEADROOM = 0.10
METADATA_TTL = 3600
METADATA_TIMEOUT = (1, 2)
LOCAL_METADATA_RETRY = 5
STALE_WAIT = 0.5   # a reply waits this long for fresh details before using the last known ones
TOKENIZE_TIMEOUT = 0.2
TOKENIZE_BUDGET_SECONDS = 1.0
TOKEN_COUNT_CACHE_SIZE = 8192  # exact counts kept across replies (about 1 MB)
# Budget one token per two ASCII characters, including punctuation (ordinary
# English and Malay prose pack more per token). Allow two per non-ASCII code
# point for split CJK characters, accents and Indic letters/combining marks.
# These are estimates for typical prose, with input_ceiling's margin on top.
ASCII_CHARS_PER_TOKEN = 2
NON_ASCII_TOKENS_PER_CHAR = 2
OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
SUMMARY_CHUNK_TOKENS = 2048
MESSAGE_FRAMING = 12
REQUEST_FRAMING = 16
IMAGE_TOKENS = 2048
VIDEO_FRAME_TOKENS = 384
OPENAI_VIDEO_FRAME_TOKENS = 1024
VIDEO_TOKENS_PER_SECOND = 350
GEMINI_LOW_RES_TOKENS_PER_SECOND = 110
AGENTIC_TOKENS_PER_SECOND = 35
AGENTIC_MIN_ESTIMATE_TOKENS = 4096
AGENTIC_MAX_ESTIMATE_TOKENS = 24576
UNKNOWN_VIDEO_TOKENS = 32768
DEFAULT_REPLY_ALLOWANCE = 4096
RECALL_SHARE = 0.08
BUILTIN_RECALL_CAP = 1200
CUSTOM_RECALL_CAP = 6000
MEMORY_RESERVE_BUILTIN = 600   # tokens reserved before verbatim cut when sidecar memory slot is present
MEMORY_RESERVE_CUSTOM = 1000
MEMORY_RESERVE_SHARE = 0.08    # cap reservation as a share of ceiling so tiny ceilings still leave room
LEGACY_ALLOWANCE = 10096
LEGACY_AUTO_CAP = 40000
MIN_TOTAL_CAP = 500
MAX_TOTAL_CAP = 1_000_000
RESULT_TRUNCATED = "\n[Lookup output shortened to fit the context.]"


@dataclass(frozen=True)
class ModelLimits:
    total: int | None
    input_limit: int | None = None
    estimated: bool = False
    completion_limit: int | None = None

    def total_or(self, prompt_cap):
        return self.total if self.total is not None else prompt_cap


UNKNOWN_LIMITS = ModelLimits(None, estimated=True)
# A local server that does not report its size: the prompt cap decides. A guess
# here would overrule the cap, and a small one leaves no room for her instructions.
LOCAL_UNKNOWN_LIMITS = ModelLimits(None, estimated=True)

# Published model cards: developers.openai.com/api/docs/models and
# docs.cloud.google.com/gemini-enterprise-agent-platform/models.
# List aliases and snapshots explicitly. Unrecognized cloud IDs use metadata.
_OPENAI_WINDOWS = {
    1_050_000: (
        "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna",
        "gpt-5.4", "gpt-5.4-2026-03-05", "gpt-5.4-pro", "gpt-5.4-pro-2026-03-05",
        "gpt-5.5", "gpt-5.5-pro",
    ),
    1_047_576: (
        "gpt-4.1", "gpt-4.1-2025-04-14", "gpt-4.1-mini", "gpt-4.1-mini-2025-04-14",
        "gpt-4.1-nano", "gpt-4.1-nano-2025-04-14",
    ),
    400_000: (
        "gpt-5", "gpt-5-2025-08-07", "gpt-5-mini", "gpt-5-mini-2025-08-07",
        "gpt-5-nano", "gpt-5-nano-2025-08-07", "gpt-5-pro", "gpt-5-pro-2025-10-06",
        "gpt-5.1", "gpt-5.1-2025-11-13", "gpt-5.2", "gpt-5.2-2025-12-11",
        "gpt-5.2-pro", "gpt-5.2-pro-2025-12-11", "gpt-5.4-mini", "gpt-5.4-nano",
        "gpt-5.4-mini-2026-03-17", "gpt-5.4-nano-2026-03-17", "chat-latest",
    ),
    200_000: (
        "o1", "o1-2024-12-17", "o1-pro", "o1-pro-2025-03-19",
        "o3", "o3-2025-04-16", "o3-pro", "o3-pro-2025-06-10",
        "o3-mini", "o3-mini-2025-01-31", "o4-mini", "o4-mini-2025-04-16",
    ),
    128_000: (
        "gpt-4o", "gpt-4o-2024-05-13", "gpt-4o-2024-08-06", "gpt-4o-2024-11-20",
        "gpt-4o-mini", "gpt-4o-mini-2024-07-18", "chatgpt-4o-latest",
        "chatgpt-4o-latest-2025-03-26", "gpt-5-chat-latest", "gpt-5.1-chat-latest",
        "gpt-5.2-chat-latest", "gpt-5.3-chat-latest",
        "gpt-4-turbo", "gpt-4-turbo-2024-04-09", "gpt-4-turbo-preview",
        "gpt-4-0125-preview", "gpt-4-1106-preview", "o1-mini", "o1-mini-2024-09-12",
        "o1-preview", "o1-preview-2024-09-12",
    ),
    16_385: ("gpt-3.5-turbo", "gpt-3.5-turbo-0125", "gpt-3.5-turbo-1106"),
    8192: ("gpt-4", "gpt-4-0613", "gpt-4-0314"),
}
_OPENAI_LIMITS = {model: ModelLimits(window) for window, models in _OPENAI_WINDOWS.items()
                  for model in models}
_VERTEX_INPUTS = {
    2_097_152: ("gemini-1.5-pro", "gemini-1.5-pro-001", "gemini-1.5-pro-002"),
    1_048_576: (
        "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash",
        "gemini-3.1-pro-preview", "gemini-3.1-pro-preview-customtools",
        "gemini-3.1-flash-lite", "gemini-3.1-flash-lite-preview",
        "gemini-3-flash-preview", "gemini-3-pro-preview",
        "gemini-2.5-pro", "gemini-2.5-flash", "gemini-2.5-flash-lite",
        "gemini-2.5-pro-preview-06-05", "gemini-2.5-flash-preview-09-2025",
        "gemini-2.5-flash-lite-preview-09-2025",
        "gemini-2.0-flash", "gemini-2.0-flash-001",
        "gemini-2.0-flash-lite", "gemini-2.0-flash-lite-001",
        "gemini-1.5-flash", "gemini-1.5-flash-001", "gemini-1.5-flash-002",
    ),
}
_VERTEX_LIMITS = {model: ModelLimits(window, window) for window, models in _VERTEX_INPUTS.items()
                  for model in models}
# Gemini 4 uses a shared input and output window.
_VERTEX_LIMITS.update(dict.fromkeys((
    "gemini-4-argon", "gemini-4-argon-cyber-permissive",
    "gemini-4-carbon", "gemini-4-carbon-cyber-permissive",
    "gemini-4-hydrogen", "gemini-4-neon", "gemini-4-neon-cyber-permissive",
), ModelLimits(1_048_576)))


def _positive(value):
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def total_cap(value):
    return max(MIN_TOTAL_CAP, min(MAX_TOTAL_CAP, int(value)))


def migrate_total_cap(value, *, history_only=False, automatic=None):
    if automatic is not None and value == automatic:
        return None
    return total_cap(value + LEGACY_ALLOWANCE if history_only else value)


def automatic_cap(limits, *, local):
    """The total prompt cap when the user set none."""
    if not local:
        return DEFAULT_TOTAL_CAP_CLOUD
    if limits.estimated or not limits.total:
        return DEFAULT_TOTAL_CAP_LOCAL
    return min(limits.total, AUTOMATIC_CAP_LOCAL_MAX)


def input_ceiling(limits, user_cap, reply_allowance):
    total = limits.total_or(user_cap)
    # Keep the configured reservation under the user's cap even if the
    # catalog reports a smaller completion limit for the model.
    model_reply = min(reply_allowance, limits.completion_limit or reply_allowance)
    capacity = min(user_cap - reply_allowance, total - model_reply,
                   limits.input_limit or total)
    return max(0, capacity - max(MIN_MARGIN, math.ceil(capacity * MARGIN_SHARE)))


_metadata = {}
_metadata_lock = threading.Lock()


def _cached_metadata(key, fetch, *, wait=False, retry_after=METADATA_TTL, ttl_seconds=METADATA_TTL,
                     keep_stale=False, patience=sum(METADATA_TIMEOUT)):
    """Refresh outside the reply path. A settings read may wait briefly.
    `keep_stale`: an expired answer stays usable while it is refreshed and
    after a refresh that failed. Only a new model listing forgets it."""
    # A waiter woken by such a listing asks the new server once.
    for _ in range(2):
        value, pending = _metadata_entry(key, fetch, retry_after, ttl_seconds, keep_stale)
        if pending is None:
            return value
        if not wait:
            break
        usable = keep_stale and value is not None and not _model_missing(value)
        finished = pending.wait(STALE_WAIT if usable else patience)
        with _metadata_lock:
            entry = _metadata.get(key)
        if entry is not None and entry[2] is None:
            return entry[1]
        if not finished:
            break
    return value if keep_stale else None


def _model_missing(value):
    return isinstance(value, dict) and bool(value.get("model_missing"))


def _may_change_soon(value):
    """A missing model may be loading, and one that is not loaded loads with its first reply."""
    return _model_missing(value) or isinstance(value, dict) and bool(value.get("not_loaded"))


def _metadata_entry(key, fetch, retry_after, ttl_seconds, keep_stale):
    """(value, None) while fresh, else (last value, the running refresh)."""
    with _metadata_lock:
        expiry, value, pending = _metadata.get(key, (0, None, None))
        if expiry > time.monotonic():
            return value, None
        if pending is None:
            pending = threading.Event()
            _metadata[key] = expiry, value, pending

            def refresh():
                try:
                    result = fetch()
                except Exception:
                    result = None
                with _metadata_lock:
                    ttl = retry_after if result is None or _may_change_soon(result) else ttl_seconds
                    if result is None and keep_stale and not _model_missing(value):
                        result = value
                    # A new model listing may have invalidated this exact fetch.
                    if _metadata.get(key, (0, None, None))[2] is pending:
                        _metadata[key] = time.monotonic() + ttl, result, None
                pending.set()

            threading.Thread(target=refresh, daemon=True, name="context-metadata").start()
        return value, pending


def _provider_matches(route, names):
    tag = str(route.get("tag") or route.get("provider_slug") or "").lower()
    name = str(route.get("provider_name") or "").lower()
    return any(value in (name, name.replace(" ", "-"), tag) or tag.startswith(value + "/")
               for value in (str(n).lower() for n in names))


def openrouter_limits(endpoints, policy, required_parameters=()):
    """Tightest total and input limits across routes eligible for this call."""
    eligible = []
    for route in endpoints:
        if policy.get("only") and not _provider_matches(route, policy["only"]):
            continue
        if _provider_matches(route, policy.get("ignore") or ()):
            continue
        if policy.get("require_parameters") and not set(required_parameters).issubset(
                route.get("supported_parameters") or ()):
            continue
        if policy.get("zdr") and route.get("is_zdr") is False:
            continue
        if policy.get("data_collection") == "deny" and route.get("data_collection") == "allow":
            continue
        if policy.get("quantizations") and route.get("quantization") and (
                route["quantization"] not in policy["quantizations"]):
            continue
        limits = policy.get("max_price") or {}
        prices = route.get("pricing") or {}
        if any(Decimal(str(prices[name])) > Decimal(str(limit))
               for name, limit in limits.items() if name in prices and limit is not None):
            continue
        eligible.append(route)
    if policy.get("allow_fallbacks") is False and policy.get("order"):
        eligible = [r for r in eligible if _provider_matches(r, policy["order"])]
    if not eligible:
        return UNKNOWN_LIMITS
    totals = [_positive(r.get("context_length")) for r in eligible]
    inputs = [_positive(r.get("max_prompt_tokens")) or total
              for r, total in zip(eligible, totals)]
    return ModelLimits(min(filter(None, totals), default=None),
                       min(filter(None, inputs), default=None), estimated=0 in totals)


def _router_metadata(model, policy, required_parameters, wait):
    slug, sep, variant = model.partition(":")
    if slug.count("/") != 1 or (sep and variant not in {"free", "nitro", "floor", "online"}):
        return UNKNOWN_LIMITS
    key = ("openrouter", model, json.dumps(policy, sort_keys=True), required_parameters)

    def fetch():
        url = OPENROUTER_MODELS_URL + "/" + quote(slug, safe="/") + "/endpoints"
        response = requests.get(url, timeout=METADATA_TIMEOUT)
        response.raise_for_status()
        endpoints = response.json()["data"]["endpoints"]
        if variant == "free":
            endpoints = [r for r in endpoints if all(
                Decimal(str((r.get("pricing") or {}).get(k, 1))) == 0
                for k in ("prompt", "completion"))]
        return openrouter_limits(endpoints, policy, required_parameters)

    return _cached_metadata(key, fetch, wait=wait) or UNKNOWN_LIMITS


def _catalog_metadata(model, wait):
    def fetch():
        response = requests.get(OPENROUTER_MODELS_URL, timeout=METADATA_TIMEOUT,
                                allow_redirects=False)
        response.raise_for_status()
        return {row["id"].lower(): row for row in response.json()["data"]
                if isinstance(row, dict) and isinstance(row.get("id"), str)}

    catalog = _cached_metadata(("openrouter-models",), fetch, wait=wait)
    entry = (catalog or {}).get(model)
    if entry is None:
        return UNKNOWN_LIMITS
    top = entry.get("top_provider")
    top = top if isinstance(top, dict) else {}
    total = _positive(entry.get("context_length")) or _positive(top.get("context_length"))
    prompt = _positive(top.get("max_prompt_tokens")) or _positive(entry.get("max_prompt_tokens"))
    completion = _positive(top.get("max_completion_tokens"))
    return ModelLimits(total or None, prompt or None, estimated=not total,
                       completion_limit=completion or None)


def _server_root(base_url):
    return base_url.rstrip("/").removesuffix("/v1")


def _local_metadata_key(base_url, model):
    return "local", _server_root(base_url), model.strip()   # llama.cpp tells "Qwen" and "qwen" apart


def _without_state(facts):
    return {name: {**model, "state": ""} for name, model in facts.items()}


def remember_local_models(base_url, facts):
    """Reuse a Settings probe, including authenticated listings. Never store credentials.
    A listing stays until the next one: a helper server is only listed in Settings."""
    root = _server_root(base_url)
    with _metadata_lock:
        listing = ("local-models", root)
        if not facts and listing not in _metadata:
            # Another program, and Settings never listed the engine before it.
            for key, (_, value, pending) in list(_metadata.items()):
                if key[:2] == ("local", root) and isinstance(value, dict) and (
                        local_server_caps.engine_of(value) in local_server_caps.ENGINES):
                    del _metadata[key]
                    if pending is not None:
                        pending.set()
            return
        previous = _metadata.get(listing)
        _metadata[listing] = float("inf"), facts, None
        # Loading or unloading a model changes only its state, not what it can do.
        if previous and _without_state(previous[1]) == _without_state(facts):
            return
        for key, (_, _, pending) in list(_metadata.items()):
            if key[:2] == ("local", root):
                del _metadata[key]
                if pending is not None:
                    pending.set()


def listed_local_model(base_url, model):
    key = ("local-models", _server_root(base_url))
    with _metadata_lock:
        _, facts, _ = _metadata.get(key, (0, {}, None))
        return facts.get(model)


def local_listing(base_url, model, props):
    """What the listing says about this model. A listing read together with
    these properties comes first, then the one Settings saved."""
    own = (props or {}).get("_listing")
    return own or local_server_caps.trusted_listing(props, listed_local_model(base_url, model))


def read_template_props(base_url, model, headers):
    """One model's /props for a Settings check, {} when it does not answer.
    Never asks a server to load a model."""
    try:
        response = requests.get(_server_root(base_url) + "/props", headers=headers,
                                params={"model": model, "autoload": "false"},
                                timeout=METADATA_TIMEOUT, allow_redirects=False)
        props = response.json() if response.status_code == 200 else {}
        return props if isinstance(props, dict) else {}
    except Exception:
        return {}


def _configured_context(row):
    """The size a listed model will load with, from the options its server gives it."""
    status = row.get("status") if isinstance(row, dict) else None
    args = status.get("args") if isinstance(status, dict) else None
    if not isinstance(args, list):
        return 0
    given = dict(zip(args, args[1:]))
    if given.get("--parallel", "1") != "1" and "--kv-unified" not in args:
        return 0   # split between the reply slots: only the loaded model knows
    size = given.get("--ctx-size")
    return int(size) if isinstance(size, str) and size.isdigit() else 0


def _read_routed_properties(get, model):
    """One model's properties on a llama.cpp server that offers several. Never
    makes it load a model: Settings asks too, and a load can take minutes."""
    response = get("/props", params={"model": model, "autoload": "false"})
    if response.status_code == 200:
        props = response.json()
        return {**props, "routed": True} if isinstance(props, dict) else {}
    if response.status_code != 400:
        response.raise_for_status()
        return {}
    # Not loaded yet. Its first reply loads it; until then the listing knows.
    context = 0
    listing = get("/v1/models")
    if listing.status_code == 200:
        data = listing.json()
        rows = data.get("data") if isinstance(data, dict) else None
        for row in rows if isinstance(rows, list) else ():
            if isinstance(row, dict) and row.get("id") == model:
                context = _configured_context(row)
    return {"routed": True, "not_loaded": True, "default_generation_settings": {"n_ctx": context}}


def _read_local_properties(base_url, model, api_key):
    """One server's own answers, read together so they cannot disagree. The key
    goes only to the address it belongs to, and only when that asks for one."""
    root = _server_root(base_url)
    keyed = {}

    def get(path, **options):
        options.update(timeout=METADATA_TIMEOUT, allow_redirects=False)
        response = requests.get(root + path, **options)
        if response.status_code in (401, 403) and api_key:
            response = requests.get(root + path, headers={"Authorization": "Bearer " + api_key}, **options)
            if response.status_code not in (401, 403):
                keyed["_keyed"] = True
        return response

    def listing():
        """(status, {model: facts})"""
        response = get("/v1/models")
        if response.status_code != 200:
            return response.status_code, {}
        data = response.json()
        return 200, local_server_caps.catalog(data.get("data") if isinstance(data, dict) else None)

    locked = {"locked": True, "keyless": not api_key}
    response = get("/props")
    if response.status_code in (401, 403):
        return locked
    if response.status_code in (404, 405):
        # An older engine without this route, or another program. A saved
        # listing cannot tell: ask who is there now.
        status, facts = listing()
        if status in (401, 403):
            return locked
        if not facts:
            return {}
        props = {"build_info": next(iter(facts.values()))["engine"], **keyed}
        return {**props, "_listing": facts[model]} if model in facts else props
    response.raise_for_status()
    props = response.json()
    if not isinstance(props, dict):
        return {}
    if props.get("role") == "router" and model:
        return {**_read_routed_properties(get, model), **keyed}
    if (local_server_caps.engine_of(props) == "basalt" and model
            and props.get("model_alias") != model):
        # A multi-model Basalt shows its current model by default.
        selected = get("/props", params={"model": model})
        if selected.status_code == 404:
            return {"build_info": "basalt", "model_missing": True, **keyed}
        selected.raise_for_status()
        props = selected.json()
        if not isinstance(props, dict):
            return {}
    props = {**{k: v for k, v in props.items() if k not in ("_listing", "_keyed")}, **keyed}
    if (local_server_caps.engine_of(props) in local_server_caps.ENGINES
            and not local_server_caps.trusted_listing(props, listed_local_model(base_url, model))):
        # Settings has not listed this server (a helper, or a new engine on the
        # same address): its listing names the supported reasoning levels.
        try:
            own = listing()[1].get(model)
        except Exception:
            own = None   # the properties alone are enough to answer
        if own and local_server_caps.trusted_listing(props, own):
            props["_listing"] = own
    return props


def local_server_properties(base_url, model, *, wait=False, api_key=None):
    """Reuse the local server's /props response for context and request compatibility."""
    key = _local_metadata_key(base_url, model)

    def read():
        return _cached_metadata(
            key, lambda: _read_local_properties(base_url, model, api_key), wait=wait,
            retry_after=LOCAL_METADATA_RETRY, ttl_seconds=local_server_caps.PROPS_TTL,
            # Up to three requests: properties, the chosen model, the listing.
            keep_stale=True, patience=3 * sum(METADATA_TIMEOUT))

    if not api_key:
        # Without the key this server only says no: leave its answer to the
        # callers that have one.
        with _metadata_lock:
            known = _metadata.get(key, (0, None, None))[1]
        if isinstance(known, dict) and known.get("_keyed"):
            return known
    props = read()
    if api_key and (props or {}).get("keyless"):
        # A caller without a key was turned away first: ask again with it.
        with _metadata_lock:
            entry = _metadata.get(key)
            if entry is not None and entry[1] is props and entry[2] is None:
                del _metadata[key]
        return read() or props
    return props


def _local_context(props):
    # /props reports the context per request, including when slots share KV.
    settings = (props or {}).get("default_generation_settings")
    return _positive(settings.get("n_ctx")) if isinstance(settings, dict) else 0


def resolve_limits(base_url, model, *, local=False, builtin_window=None,
                   options=None, wait=False, api_key=None):
    """Resolve model metadata, leaving an unknown cloud total to the prompt cap."""
    if builtin_window:
        return ModelLimits(builtin_window)
    host = (urlsplit(base_url).hostname or "").lower()
    model = model.strip() if local else model.strip().lower()
    options = options or {}
    if host == "openrouter.ai":
        policy = options.get("provider") or {}
        required = (tuple(sorted(k for k, value in options.items() if value is not None
                                 and k not in {"provider", "models", "extra_body"}))
                    if policy.get("require_parameters") else ())
        models = (model, *(options.get("models") or ()))
        limits = [_router_metadata(m, policy, required, wait)
                  for m in dict.fromkeys(models)]
        return ModelLimits(min((item.total for item in limits if item.total), default=None),
                           min(filter(None, (item.input_limit or item.total for item in limits)),
                               default=None),
                           any(item.estimated for item in limits))
    if host == "api.openai.com":
        known = _OPENAI_LIMITS.get(model.removeprefix("openai/"))
        if known is not None:
            return known
        if model and "/" not in model:
            model = "openai/" + model
    elif host == "aiplatform.googleapis.com" or host.endswith("-aiplatform.googleapis.com") \
            or host == "generativelanguage.googleapis.com":
        known = _VERTEX_LIMITS.get(model.removeprefix("publishers/google/").removeprefix("models/").removeprefix("google/"))
        if known is not None:
            return known
        if model and "/" not in model:
            model = "google/" + model
    elif local:
        if not base_url:
            return LOCAL_UNKNOWN_LIMITS
        context = _positive(options.get("n_ctx") or os.environ.get("AMADEUS_LLAMA_N_CTX"))
        if not context:
            props = local_server_properties(base_url, model, wait=wait, api_key=api_key)
            listed = local_listing(base_url, model, props)
            context = _local_context(props) or (listed or {}).get("context")
        return ModelLimits(context) if context else LOCAL_UNKNOWN_LIMITS
    return _catalog_metadata(model, wait) if host and model else UNKNOWN_LIMITS


def _binding(client):
    options = {}
    while (inner := getattr(client, "__dict__", {}).get("bound")) is not None and inner is not client:
        options = {**(client.__dict__.get("kwargs") or {}), **options}
        client = inner
    return client, options


def client_options(client, *, base_client=None, extra=None):
    core, bound = _binding(client)
    core = base_client or core
    options = {**(getattr(core, "model_kwargs", None) or {}),
               **(getattr(core, "extra_body", None) or {}), **bound,
               **(bound.get("extra_body") or {}), **(extra or {})}
    return core, options


def reply_allowance(client, options, *, output_tokens=None):
    if getattr(client, "supports_output_limit", True) is False:
        return DEFAULT_REPLY_ALLOWANCE
    if output_tokens:
        return output_tokens
    return (_positive(options.get("max_completion_tokens") or options.get("max_tokens")
                      or getattr(client, "max_tokens", None)) or DEFAULT_REPLY_ALLOWANCE)


@functools.lru_cache(maxsize=32)
def _tokenizer(model):
    if model not in _OPENAI_LIMITS:
        return None
    try:
        import tiktoken
        # Use a local encoding when available. A cold cache can require a
        # download, so it is loaded by the same nonblocking metadata worker.
        return tiktoken.encoding_for_model(model)
    except Exception:
        return None


_encodings = {}


def warm_tokenizer(model):
    if model in _OPENAI_LIMITS:
        def load():
            _encodings[model] = _tokenizer(model)
        _cached_metadata(("tokenizer", model), load)


def byte_tokens(text):
    """UTF-8 size for provider-independent byte limits."""
    return len(text.encode("utf-8", errors="replace"))


def _estimate_text(text):
    ascii_chars = len(text) if text.isascii() else sum(ch.isascii() for ch in text)
    return (math.ceil(ascii_chars / ASCII_CHARS_PER_TOKEN)
            + (len(text) - ascii_chars) * NON_ASCII_TOKENS_PER_CHAR)


_token_counts = OrderedDict()
_token_counts_lock = threading.Lock()


class _LocalTokenizer:
    """Exact llama-server counts, with bounded HTTP time for one prompt plan."""

    def __init__(self, server, model, request_model=None):
        self.url = server + "/tokenize"
        self.request_model = request_model
        self.model = model
        self.deadline = time.monotonic() + TOKENIZE_BUDGET_SECONDS
        self.failed = False

    def count(self, text):
        if not text:
            return 0
        key = self.url, self.model, hashlib.sha256(text.encode("utf-8", errors="replace")).digest()
        with _token_counts_lock:
            if key in _token_counts:
                _token_counts.move_to_end(key)
                return _token_counts[key]
        remaining = self.deadline - time.monotonic()
        if not self.failed and remaining > 0:
            try:
                body = {"content": text}
                if self.request_model:
                    body.update(model=self.request_model, parse_special=False)
                response = requests.post(self.url, json=body,
                                         timeout=min(TOKENIZE_TIMEOUT, remaining),
                                         allow_redirects=False)
                response.raise_for_status()
                tokens = response.json()["tokens"]
                if not isinstance(tokens, list):
                    raise ValueError("Expected a token list")
            except (requests.RequestException, ValueError, KeyError, TypeError):
                self.failed = True
            else:
                with _token_counts_lock:
                    _token_counts[key] = len(tokens)
                    _token_counts.move_to_end(key)
                    if len(_token_counts) > TOKEN_COUNT_CACHE_SIZE:
                        _token_counts.popitem(last=False)
                return len(tokens)
        return _estimate_text(text)


def _guess_parts(text):
    """The character guess split into (ASCII part, non-ASCII part)."""
    ascii_chars = len(text) if text.isascii() else sum(ch.isascii() for ch in text)
    return (math.ceil(ascii_chars / ASCII_CHARS_PER_TOKEN),
            (len(text) - ascii_chars) * NON_ASCII_TOKENS_PER_CHAR)


class _CalibratedEstimate:
    """Scale prose and non-ASCII together. Leave dense ASCII at least unscaled."""

    def __init__(self, ratio, mix=None, *, fitted=False):
        self.ratio = ratio
        self.mix = mix
        self.fitted = fitted

    def for_prompt(self, messages, schema, ceiling):
        # Include fixed instructions and recent history, never the entire archive.
        def sample():
            if schema:
                yield json.dumps(schema, ensure_ascii=False)
            remaining = ceiling
            for history in (False, True):
                for m in reversed(messages):
                    if ("_window_exchange" in m) != history:
                        continue
                    content = m.get("content", "")
                    parts = content if isinstance(content, list) else [{"text": content}]
                    for part in parts:
                        text = part.get("text") if isinstance(part, dict) else None
                        if isinstance(text, str):
                            yield text
                            remaining -= _estimate_text(text)
                    if history and remaining <= 0:
                        return
        current = token_calibration.composition(sample())
        scale = token_calibration.adjusted(self.ratio, self.mix, current)
        return _CalibratedEstimate(scale, self.mix, fitted=True)

    def count(self, text):
        if not text:
            return 0
        prose, dense, other = token_calibration.parts(text)
        scale = self.ratio
        if self.mix and not self.fitted:
            current = tuple(n / len(text) for n in (prose, dense, other))
            scale = token_calibration.adjusted(scale, self.mix, current)
        return math.ceil((prose / ASCII_CHARS_PER_TOKEN + other * NON_ASCII_TOKENS_PER_CHAR)
                         * scale + dense / ASCII_CHARS_PER_TOKEN * max(1., scale))


def count_text(text, encoding=None):
    if isinstance(encoding, (_LocalTokenizer, _CalibratedEstimate)):
        return encoding.count(text)
    return len(encoding.encode_ordinary(text)) if encoding is not None else _estimate_text(text)


def fresh_encoding(encoding):
    if isinstance(encoding, _LocalTokenizer):
        return _LocalTokenizer(encoding.url.removesuffix("/tokenize"), encoding.model,
                               encoding.request_model)
    return encoding


def _part_cost(part, encoding):
    if part.get("type") == "text":
        return count_text(part.get("text") or "", encoding) + MESSAGE_FRAMING
    if part.get("type") == "image_url":
        frame = getattr(part, "is_video_frame", False)
        if frame:
            return (OPENAI_VIDEO_FRAME_TOKENS if encoding is not None
                    and not isinstance(encoding, (_LocalTokenizer, _CalibratedEstimate))
                    else VIDEO_FRAME_TOKENS)
        return IMAGE_TOKENS
    if part.get("type") == "video_url":
        return _positive(getattr(part, "context_tokens", None)) or UNKNOWN_VIDEO_TOKENS
    if part.get("type") in ("input_audio", "file"):
        return UNKNOWN_VIDEO_TOKENS
    return count_text(json.dumps(part, ensure_ascii=False), encoding)


def message_cost(message, encoding=None):
    content = client_context.prompt_content(message) or ""
    cost = (sum(_part_cost(part, encoding) if isinstance(part, dict)
                else count_text(str(part), encoding) for part in content)
            if isinstance(content, list) else count_text(str(content), encoding))
    fields = {k: v for k, v in message.items()
              if k not in ("content", "role") and not k.startswith("_window_")}
    return MESSAGE_FRAMING + cost + (
        count_text(json.dumps(fields, ensure_ascii=False), encoding) if fields else 0)


class RenderedVideo(dict):
    """A wire-compatible part carrying the duration and optional native video
    metadata of the rendered clip."""

    def __init__(self, url, seconds, *, tokens_per_second=None, context_tokens=None,
                 video_metadata=None, media_resolution=None, processing_mode=None):
        super().__init__(type="video_url", video_url={"url": url})
        self.video_metadata = dict(video_metadata) if isinstance(video_metadata, dict) else None
        self.media_resolution = media_resolution
        self.processing_mode = processing_mode
        if self.video_metadata:
            self["video_metadata"] = self.video_metadata
        if media_resolution is not None:
            self["media_resolution"] = media_resolution
        if processing_mode is not None:
            self["processing_mode"] = processing_mode
        if context_tokens is not None and _positive(context_tokens) > 0:
            self.context_tokens = _positive(context_tokens)
        elif processing_mode == "agentic" and seconds > 0:
            rate = float(tokens_per_second) if tokens_per_second is not None else AGENTIC_TOKENS_PER_SECOND
            self.context_tokens = min(
                AGENTIC_MAX_ESTIMATE_TOKENS,
                max(AGENTIC_MIN_ESTIMATE_TOKENS, math.ceil(seconds * rate)),
            )
        elif seconds > 0:
            rate = float(tokens_per_second) if tokens_per_second is not None else VIDEO_TOKENS_PER_SECOND
            self.context_tokens = max(IMAGE_TOKENS, math.ceil(seconds * rate))
        else:
            self.context_tokens = UNKNOWN_VIDEO_TOKENS


class RenderedVideoFrame(dict):
    is_video_frame = True

    def __init__(self, url):
        super().__init__(type="image_url", image_url={"url": url})


@dataclass(frozen=True)
class PromptHistory:
    conversation_id: int
    messages: list
    verbatim_message_ids: tuple[int, ...]
    search_dropped: bool = False
    # How this plan was made, for a note turn's second pass (plan_history
    # `base`): (exchange keys, cutoff, summary as rendered, reduced).
    plan: tuple | None = field(default=None, repr=False, compare=False)
    # Actual additions to the wire, including separators and token rounding.
    memory_tokens: int = field(default=0, repr=False, compare=False)
    search_tokens: int = field(default=0, repr=False, compare=False)


class HistoryDraft(list):
    """Stored rows and summary snapshot, before the final request has a cost."""

    def __init__(self, conversation_id, messages, summary, *, recall_excluded_ids=(),
                 proactive=False, now=None):
        super().__init__(messages)
        self.conversation_id = conversation_id
        self.summary = summary
        self.last_history = None
        self.recall_excluded_ids = frozenset(recall_excluded_ids)
        self.reply_recall = None
        self.reply_memory = None
        self.recall_diag = None
        self.turn_caption = ""
        self.turn_caption_status = ""
        self.proactive = proactive
        self.now = now


class PromptTooLarge(Exception):
    """The instructions and current request exceed the input allowance.
    `needed`: their count in this plan. `size`: what a server that refused
    the request says it holds, 0 when it does not say, None when none did."""

    def __init__(self, needed=0, size=None):
        super().__init__()
        self.needed = needed
        self.size = size


def counts_are_a_guess(limits, encoding):
    """True for a local server whose own size is not known (hidden, or typed in
    AMADEUS_LLAMA_N_CTX) and whose text is counted by the high estimate. Then
    only the server can tell whether a request fits."""
    return learns_from_replies(encoding) and (
        limits.total is None or bool(_positive(os.environ.get("AMADEUS_LLAMA_N_CTX"))))


def stretched_ceiling(ceiling, needed):
    """The allowance for a request that only a guess calls too large, else 0."""
    more = needed + GUESS_STRETCH_ROOM
    return more if needed and ceiling < more <= GUESS_STRETCH_MAX else 0


_TOO_LARGE = re.compile(r"context[ _](?:size|length|window)|prompt is too long", re.I)
_REFUSES = re.compile(r"exceed|greater|longer|larger|maximum|too (?:long|large)", re.I)
_SERVER_SIZE = re.compile(r"(?:\bn_ctx\b|context[ _](?:size|length|window))\W{0,4}(?:(?:of|is|only)\s+){0,2}(\d[\d,]*)", re.I)


def size_in_rejection(error):
    """None unless the server turned the request down as too large. Else the
    context size it names, 0 when it names none."""
    text = str(error)
    if not (_TOO_LARGE.search(text) and _REFUSES.search(text)):
        return None
    sizes = [int(n.replace(",", "")) for n in _SERVER_SIZE.findall(text)]
    return next((n for n in reversed(sizes) if n >= MIN_TOTAL_CAP), 0)


def suggested_size(size):
    """The context size to ask for after `size` was too small. 0 when hers is
    already comfortable: then only this one request is too large."""
    return next((n for n in (SMALLEST_USEFUL_CONTEXT, COMFORTABLE_CONTEXT) if size < n), 0)


def prompt_owner(messages):
    return messages[0].get("_window_owner") if messages else None


def _wire(message):
    wire = {k: v for k, v in message.items() if not k.startswith("_window_")}
    if "_window_show_client" in message:
        wire["content"] = client_context.prompt_content(message)
    return wire


def provider_messages(messages):
    return [_wire(m) if isinstance(m, dict) else m for m in messages]


def _without_optional(message, *, downgrade_results=False):
    if message.get("_window_optional"):
        return None
    if "_window_required_content" in message and not message.get("_window_desk_parts"):
        if downgrade_results or not message.get("_window_result"):
            reduced = {k: v for k, v in message.items() if k != "_window_required_content"}
            reduced["content"] = message["_window_required_content"]
            return reduced
    bases = message.get("_window_bases")
    if bases and isinstance(message["content"], str) and message["content"].startswith(bases[0]):
        reduced = {**message, "content": bases[1] + message["content"][len(bases[0]):]}
        memory = reduced.get("_window_memory")
        if memory is not None:
            reduced["_window_memory"] = (message.get("_window_required_memory_offset", memory[0]), memory[1])
        recall = reduced.get("_window_recall")
        if recall is not None:
            reduced["_window_recall"] = (message.get("_window_required_recall_offset", recall[0]), recall[1])
        return reduced
    return message


def _truncate_text(text, budget, encoding):
    result = RESULT_TRUNCATED
    low, high = 0, len(text)
    while low < high:
        cut = (low + high + 1) // 2
        candidate = text[:cut].rstrip() + RESULT_TRUNCATED
        if count_text(candidate, encoding) <= budget:
            low, result = cut, candidate
        else:
            high = cut - 1
    return result


def _shorten_results(messages, excess, encoding):
    # Pass 1: if any multimodal _window_result message carries preview images
    # (e.g., YouTube storyboard stills), drop those images first before cutting text.
    has_result_images = any(
        m.get("_window_result") and isinstance(m.get("content"), list)
        and any(isinstance(p, dict) and p.get("type") == "image_url" for p in m["content"])
        for m in messages
    )
    if has_result_images:
        trimmed = []
        changed = False
        for message in messages:
            content = message.get("content")
            if message.get("_window_result") and isinstance(content, list):
                if any(isinstance(p, dict) and p.get("type") == "image_url" for p in content):
                    changed = True
                    if "_window_required_content" in message:
                        updated = {k: v for k, v in message.items() if k != "_window_required_content"}
                        updated["content"] = message["_window_required_content"]
                        message = updated
                    else:
                        kept = [p for p in content if not (isinstance(p, dict) and p.get("type") == "image_url")]
                        message = {**message, "content": kept}
            trimmed.append(message)
        if changed:
            return trimmed

    # Pass 2: shorten text across both plain-string and multimodal list _window_result messages.
    def _result_text_cost(m):
        c = m.get("content")
        if isinstance(c, str):
            return count_text(c, encoding)
        if isinstance(c, list):
            return sum(count_text(p.get("text") or "", encoding)
                       for p in c if isinstance(p, dict) and p.get("type") == "text")
        return 0

    results = [m for m in messages if m.get("_window_result") and isinstance(m.get("content"), (str, list))]
    if not results:
        return messages
    available = sum(_result_text_cost(m) for m in results) - excess
    notice_cost = count_text(RESULT_TRUNCATED, encoding)
    # Keep short results whole. Share their unused room among the longer ones.
    for remaining, size in zip(range(len(results), 0, -1), sorted(map(_result_text_cost, results))):
        per_result = available // remaining
        if size > per_result:
            break
        available -= size
    if per_result < notice_cost:
        return messages
    shortened = []
    for message in messages:
        content = message.get("content")
        if message.get("_window_result") and isinstance(content, str) and count_text(content, encoding) > per_result:
            message = {**message, "content": _truncate_text(content, per_result, encoding),
                       "_window_result": False}
        elif message.get("_window_result") and isinstance(content, list) and _result_text_cost(message) > per_result:
            # Join text parts, shorten cleanly, and keep any non-text parts if still needed.
            text_parts = [p.get("text") or "" for p in content if isinstance(p, dict) and p.get("type") == "text"]
            non_text = [p for p in content if not (isinstance(p, dict) and p.get("type") == "text")]
            short_text = _truncate_text("\n\n".join(t for t in text_parts if t), per_result, encoding)
            new_content = ([{"type": "text", "text": short_text}] + non_text) if non_text else short_text
            message = {**message, "content": new_content, "_window_result": False}
        shortened.append(message)
    return shortened


def recall_budget(ceiling, builtin):
    return min(int(ceiling * RECALL_SHARE), BUILTIN_RECALL_CAP if builtin else CUSTOM_RECALL_CAP)


def memory_reserve(ceiling, builtin):
    """Token room reserved for the long-term memory block before picking the verbatim window."""
    cap = MEMORY_RESERVE_BUILTIN if builtin else MEMORY_RESERVE_CUSTOM
    return min(cap, int(ceiling * MEMORY_RESERVE_SHARE))


def _splice_at(content, offset, text):
    """Splice ``text`` into ``content`` at ``offset`` with clean paragraph breaks.
    Returns ``(new_content, delta)`` where ``delta`` shifts any later slot at >= offset."""
    before, after = content[:offset], content[offset:]
    if not before or before.endswith("\n\n"):
        sep_after = "\n\n" if after and not after.startswith("\n\n") else ""
        return before + text + sep_after + after, len(text) + len(sep_after)
    sep_before = "\n" if before.endswith("\n") else "\n\n"
    sep_after = "\n\n" if after and not after.startswith("\n") else ""
    return before + sep_before + text + sep_after + after, len(sep_before) + len(text) + len(sep_after)


def _add_recall(wire, selected, ids, ceiling, schema, encoding, builtin, verbatim_since=None,
                search_room=0, reclaim=None):
    schema_cost = (
        count_text(json.dumps(schema, ensure_ascii=False), encoding) + MESSAGE_FRAMING
        if schema else 0
    )
    memory_tokens = search_tokens = 0
    shifts = {}  # index -> (mem_offset, delta)

    # Pass 1: sidecar long-term memory runs FIRST (after the initial cutoff
    # and before chat search so /context's query vector seeds ReplySearch).
    for index, message in enumerate(selected):
        mem_slot = message.get("_window_memory")
        if mem_slot is None:
            continue
        offset, render_memory = mem_slot
        target = wire[index]
        available = ceiling - REQUEST_FRAMING - schema_cost - sum(
            message_cost(m, encoding) for i, m in enumerate(wire) if i != index)
        existing_cost = message_cost(target, encoding)

        # The sidecar renders first so it can seed search. Leave the reserved
        # share intact when trimming its output against the actual wire.
        available -= search_room

        def with_memory(text, _target=target, _offset=offset):
            content, _ = _splice_at(_target["content"], _offset, text)
            return {**_target, "content": content}

        def mem_fits(text, _avail=available):
            return message_cost(with_memory(text), encoding) <= _avail

        block = render_memory(
            ids, verbatim_since, wire,
            available=available, existing_cost=existing_cost,
            fits=mem_fits if available > existing_cost else (lambda _t: False),
            count=lambda text: count_text(text, encoding),
            builtin=builtin,
        )
        if block and available > existing_cost:
            memory_tokens = max(0, message_cost(with_memory(block["content"]), encoding) - existing_cost)
        if reclaim is not None:
            revised = reclaim(memory_tokens, available - existing_cost - memory_tokens)
            if revised is not None:
                # Refresh exclusions once for a nonempty memory block. Search
                # runs only on final ids and never sees a displaced exchange twice.
                ids, verbatim_since = revised
                if block:
                    return _add_recall(wire, selected, ids, ceiling, schema, encoding, builtin,
                                       verbatim_since, search_room)
        if block and available > existing_cost:
            new_content, delta = _splice_at(target["content"], offset, block["content"])
            wire[index] = {**target, "content": new_content}
            shifts[index] = (offset, delta)
        break

    # Pass 2: chat search runs AFTER /context so it reuses the handed-off vector.
    for index, message in enumerate(selected):
        slot = message.get("_window_recall")
        if slot is None:
            continue
        offset, render = slot
        if index in shifts and offset >= shifts[index][0]:
            offset += shifts[index][1]
        target = wire[index]
        available = ceiling - REQUEST_FRAMING - schema_cost - sum(
            message_cost(m, encoding) for i, m in enumerate(wire) if i != index)
        existing_cost = message_cost(target, encoding)
        if available <= existing_cost:
            break
        budget = recall_budget(ceiling, builtin)

        def with_recall(text, _target=target, _offset=offset):
            content, _ = _splice_at(_target["content"], _offset, text)
            return {**_target, "content": content}

        def fits(text, _avail=available, _existing=existing_cost, _budget=budget):
            return message_cost(with_recall(text), encoding) <= min(_avail, _existing + _budget)

        block = render(ids, wire, budget=budget, fits=fits,
                       count=lambda text: count_text(text, encoding))
        if block:
            wire[index] = with_recall(block["content"])
            search_tokens = max(0, message_cost(wire[index], encoding) - existing_cost)
        break
    return memory_tokens, search_tokens


def _turn_only_history_pressure(messages, encoding):
    """Room used only by unpinned pictures, unusually long incoming text,
    and one-turn media/link messages (_window_turn_only)."""
    turn_only_msgs = 0
    for m in messages:
        if "_window_exchange" in m:
            continue
        if m.get("_window_turn_only"):
            turn_only_msgs += message_cost(m, encoding)
            continue
        transient = m.get("_window_turn_only_content")
        if transient:
            turn_only_msgs += message_cost({"content": transient}, encoding) - MESSAGE_FRAMING
        if m.get("_window_turn_only_notes"):
            turn_only_msgs += _picture_note_cost(m["content"], m["_window_turn_only_notes"], encoding)
    newest = next((m for m in reversed(messages) if m.get("role") == "user"
                   and (m.get("_window_ids") or m.get("_window_incoming"))), None)
    if newest is None or "_window_exchange" in newest:
        return turn_only_msgs
    content = newest.get("content")
    base = newest.get("_window_steady_content", content)
    text_cost = count_text(base, encoding) if isinstance(base, str) else 0
    pictures = (sum(_part_cost(part, encoding) for part in newest.get("_window_turn_picture_parts", ())
                    if part in content) if isinstance(content, list) else 0)
    notes = 0
    if pictures:
        for message in messages:
            picture_notes = message.get("_window_turn_picture_notes")
            if picture_notes:
                notes += _picture_note_cost(message["content"], picture_notes, encoding)
    return turn_only_msgs + pictures + notes + max(0, text_cost - STEADY_USER_TEXT_TOKENS)


def _picture_note_cost(content, notes, encoding):
    if isinstance(content, list):
        return sum(_part_cost(part, encoding) for part in content
                   if isinstance(part, dict) and part.get("text") in notes)
    if not isinstance(content, str):
        return 0
    steady = content
    for note in notes:
        steady = steady.replace("\n" + note, "", 1)
    return max(0, count_text(content, encoding) - count_text(steady.rstrip(), encoding))


class _LazyCosts(dict):
    """Costs counted on first use: a long chat's old lines are never counted."""

    def __init__(self, cost):
        super().__init__()
        self._cost = cost

    def __missing__(self, key):
        value = self[key] = self._cost(key)
        return value


def _newest_total(targets, exchange_costs, limit):
    """Sum exchange costs from the newest, stopping once the total passes `limit`
    (enough to compare with `limit`, without counting the whole chat)."""
    total = 0
    for exchange in reversed(targets):
        total += exchange_costs[exchange]
        if total > limit:
            break
    return total


def _suffix(targets, budget, exchange_costs):
    """First index of the newest exchanges that fit in `budget`."""
    cutoff = len(targets)
    for exchange in reversed(targets):
        cost = exchange_costs[exchange]
        if cost > budget:
            break
        budget -= cost
        cutoff -= 1
    return cutoff


def plan_history(messages, owner, ceiling, *, schema=None, encoding=None, builtin=False, extra=0, base=None,
                 chat_room=0):
    """Fit the complete call and return its exact stored-message coverage.

    The parts always sent (instructions, the current turn, notes after it) are
    counted first, while this plan's tokenizer budget is fresh. Chat lines are
    counted lazily from the newest and only as far as the plan looks, so a
    long chat's old lines cost nothing and the lines that are sent get exact
    counts.

    Note turns (self-awareness) plan twice: first the usual plan, then again
    with `base` = that first plan and `extra` tokens (counted by the caller
    with this same `encoding`) kept free for the note added after planning.
    The second pass keeps the first plan's summary exactly as rendered (never
    shortened, so messages[0] is unchanged) and never calls the summary
    planner again (no other summary job is queued). The note's room comes
    first out of what the first plan left free - mostly the VERBATIM_HEADROOM
    margin kept below a summary - and only beyond that are the oldest chat
    lines trimmed. Note turns never drop optional blocks: if the first plan
    needed _without_optional/_shorten_results, or the fixed part leaves no
    room for the note, PromptTooLarge is raised and the note is held."""
    # `chat_room`: raise PromptTooLarge (before any recall or summary work) when
    # less than this is left for the chat.
    # Network waits for recall or for the next touch must not consume this pass.
    original_encoding = encoding
    encoding = fresh_encoding(encoding)
    deferred = None
    second = base is not None or bool(extra)
    extra = max(0, int(extra or 0))
    limit = ceiling - extra
    if isinstance(encoding, _CalibratedEstimate) and encoding.mix and not encoding.fitted:
        encoding = encoding.for_prompt(messages, schema, ceiling)
    if second and (base is None or base.plan is None or base.plan[3]):
        raise PromptTooLarge()
    costs = {}
    desk_costs = {}
    groups = {}
    schema_cost = 0
    has_desk_parts = False
    if schema:
        schema_cost = count_text(json.dumps(schema, ensure_ascii=False), encoding) + MESSAGE_FRAMING
    fixed = REQUEST_FRAMING + schema_cost
    for i, message in enumerate(messages):
        exchange = message.get("_window_exchange")
        if exchange is None:
            costs[i] = message_cost(message, encoding)
            fixed += costs[i]
        else:
            groups.setdefault(exchange, []).append(i)
            desk_parts = message.get("_window_desk_parts") or ()
            if desk_parts:
                cost = sum(_part_cost(part, encoding) for part in desk_parts)
                desk_costs[i] = cost
                fixed += cost
                has_desk_parts = True
    if has_desk_parts:
        # When a desk picture's home leaves the window, its parts move
        # to the newest surviving user message. Reserve its text framing.
        fixed += MESSAGE_FRAMING

    # Keep the newest complete exchange ahead of optional desk material.
    # Current uploads and required recall blocks survive this step.
    if groups and not second and any(m.get("_window_has_desk") for m in messages):
        newest = groups[next(reversed(groups))]
        recent = sum(message_cost(messages[i], encoding) - desk_costs.get(i, 0) for i in newest)
        summary_floor = min(SUMMARY_MAX_TOKENS, int(ceiling * SUMMARY_SHARE)) if getattr(owner.summary, 'visible', False) else 0
        if fixed + recent + summary_floor + (memory_reserve(ceiling, builtin) if any(
                m.get("_window_memory") for m in messages) else 0) > limit:
            reduced = []
            for m in messages:
                if m.get("_window_has_desk"):
                    m = _without_optional(m)
                    if m is None:
                        continue
                    m = dict(m)
                    m.pop("_window_has_desk", None)
                reduced.append(m)
            planned = plan_history(reduced, owner, ceiling, schema=schema, encoding=original_encoding,
                                   builtin=builtin, chat_room=chat_room)
            return replace(planned, plan=planned.plan[:3] + (True,))
    if fixed > limit:
        if second:
            raise PromptTooLarge()
        # Drop optional desk/context blocks first before downgrading a turn's
        # active _window_result (e.g. YouTube stills/video) to text-only fallback.
        reduced = [m for message in messages
                   if (m := _without_optional(message, downgrade_results=False)) is not None]
        if reduced == messages:
            reduced = [m for message in messages
                       if (m := _without_optional(message, downgrade_results=True)) is not None]
        if reduced == messages:
            reduced = _shorten_results(messages, fixed - ceiling, encoding)
        if reduced != messages:
            planned = plan_history(reduced, owner, ceiling, schema=schema, encoding=original_encoding,
                                   builtin=builtin, chat_room=chat_room)
            return replace(planned, plan=planned.plan[:3] + (True,))
        raise PromptTooLarge(needed=fixed)

    room = limit - fixed
    if groups and room < chat_room:
        raise PromptTooLarge(needed=fixed)
    targets = list(groups)
    # Protect the latest complete exchange before optional reservations.
    recent = 0
    if groups:
        newest = groups[next(reversed(groups))]
        recent = sum(message_cost(messages[i], encoding) - desk_costs.get(i, 0) for i in newest)
    protected = recent if recent <= room else 0
    if second and groups and base.plan[1] < len(groups) and recent > room:
        raise PromptTooLarge()  # defer the optional note
    # An awareness pass replays the recorded blocks. Reserving their full
    # allowances again would undo the history restored on the first pass.
    if second:
        first_targets, first_cutoff, summary, _ = base.plan
        if tuple(targets) != first_targets or not messages:
            raise PromptTooLarge()
        if summary:
            lead = messages[0]
            if not isinstance(lead.get("content"), str):
                raise PromptTooLarge()
            # Only the appended summary is new. Never subtract a cached exact
            # prefix from a fallback estimate of the whole system message.
            summary_cost = count_text("\n\n" + summary, encoding)
            if summary_cost + protected > room:
                raise PromptTooLarge()
            room -= summary_cost
        reserve = base.memory_tokens
        search_room = base.search_tokens
    else:
        has_memory_slot = any(m.get("_window_memory") is not None for m in messages)
        reserve = memory_reserve(ceiling, builtin) if has_memory_slot else 0
        search_room = (recall_budget(ceiling, builtin) // 2
                       if groups and any(m.get("_window_recall") for m in messages) else 0)
    reserve = min(reserve, max(0, room - protected))
    search_room = min(search_room, max(0, room - reserve - recent))
    history_room = max(0, room - reserve - search_room)

    def wire_cost(i):
        if i not in costs:
            costs[i] = message_cost(messages[i], encoding) - desk_costs.get(i, 0)
        return costs[i]

    wire_costs = _LazyCosts(lambda exchange: sum(wire_cost(i) for i in groups[exchange]))

    if second:
        # The cache boundary was already chosen on pass one. Applying the
        # step again can remove a whole batch even when the note fits.
        cutoff = first_cutoff + _suffix(targets[first_cutoff:], history_room, wire_costs)
    else:
        # Count the durable plan independently of the media and notes on this turn.
        steady_encoding = fresh_encoding(encoding)
        lead = messages[0] if messages else {}
        steady_fixed = REQUEST_FRAMING + schema_cost + message_cost(
            {"content": lead.get("_window_steady_content", lead.get("content", ""))}, steady_encoding)
        steady_room = max(0, ceiling - steady_fixed - reserve)

        def steady_cost(i):
            if "_window_steady_content" in messages[i]:
                return message_cost({"content": messages[i]["_window_steady_content"]}, steady_encoding)
            return wire_cost(i)

        steady_costs = _LazyCosts(lambda exchange: sum(steady_cost(i) for i in groups[exchange]))
        summary_cap = min(SUMMARY_MAX_TOKENS, int(ceiling * SUMMARY_SHARE))
        steady_verbatim = min(max(0, steady_room - summary_cap), int(steady_room * VERBATIM_SHARE))
        planned = 0
        if owner.summary is not None:
            normal_room = max(0, room - reserve + _turn_only_history_pressure(messages, encoding))
            steady_overflow = _newest_total(targets, steady_costs, steady_room) > steady_room
            if (steady_overflow or _newest_total(targets, wire_costs, normal_room) > normal_room
                    or getattr(owner.summary, "visible", False)):
                normal_verbatim = max(0, normal_room - summary_cap)
                required = _suffix(targets, normal_verbatim, wire_costs)
                headroom = _suffix(targets, int(normal_verbatim * (1 - VERBATIM_HEADROOM)), wire_costs)
                if steady_overflow:
                    required = max(required, _suffix(targets, steady_verbatim, steady_costs))
                    headroom = max(headroom, _suffix(
                        targets, int(steady_verbatim * (1 - VERBATIM_HEADROOM)), steady_costs))
                end = len(targets)
                planned = owner.summary.batch_cutoff(targets, _stepped_start(required, end),
                                                     _stepped_start(headroom, end))
        if protected:
            planned = min(planned, len(targets) - 1)
        render_cap = 0
        cutoff = 0
        if (planned or _newest_total(targets, wire_costs, history_room) > history_room
                or getattr(owner.summary, "visible", False)):
            render_cap = min(summary_cap, history_room - protected)
            if render_cap < summary_cap and render_cap > SUMMARY_RENDER_STEP:
                render_cap -= render_cap % SUMMARY_RENDER_STEP
            cutoff = max(planned, _stepped_start(_suffix(targets, history_room - render_cap, wire_costs),
                                                 len(targets)))
        summary = ""
        if owner.summary is not None:
            snapshot = owner.summary
            # Memory can give space back. Do not queue a fold for exchanges
            # until the final visible boundary is known.
            if reserve and planned and getattr(snapshot, "schedule", False) is True:
                deferred = snapshot
                snapshot = snapshot.read_only()
            summary = snapshot.select(targets[:planned], render_cap, encoding, steady_verbatim,
                                      planned_cap=summary_cap, planned_encoding=steady_encoding)
        if render_cap and not summary and cutoff > planned:
            cutoff = max(planned, _stepped_start(_suffix(targets, history_room, wire_costs),
                                                 len(targets)))
    kept = set(targets[cutoff:])
    selected = [m for m in messages if m.get("_window_exchange") is None
                or m["_window_exchange"] in kept]
    ids = tuple(mid for m in selected for mid in m.get("_window_ids", ()))
    verbatim_times = [m["_window_created_at"] for m in selected if "_window_created_at" in m]
    verbatim_since = min(verbatim_times) if verbatim_times else None
    wire = provider_messages(selected)
    moved = [part for m in messages if (exchange := m.get("_window_exchange")) is not None
             and exchange not in kept for part in m.get("_window_desk_parts", ())]
    if moved:
        newest_user = next((wire[i] for i in reversed(range(len(selected)))
                            if selected[i]["role"] == "user"
                            and (selected[i].get("_window_ids") or selected[i].get("_window_incoming"))), None)
        if newest_user is None:
            newest_user = next((m for m in reversed(wire) if m["role"] == "user"), None)
        print("[Amadeus] Desk pictures moved to the latest user turn after history trimming.")
        if newest_user is None:
            wire.append({"role": "user", "content": moved})
        else:
            content = newest_user["content"]
            parts = content if isinstance(content, list) else (
                [{"type": "text", "text": content}] if content else [])
            newest_user["content"] = parts + moved
    if summary:
        wire[0]["content"] += "\n\n" + summary
    # A trimmed exchange no longer explains where its optional file came
    # from. Keep it beside the oldest surviving turn only if its label fits.
    displaced = [i for i, m in enumerate(selected) if "_window_desk_home" in m
                 and m["_window_desk_home"] not in kept]
    if displaced:
        import source_tags
        spare = (limit - REQUEST_FRAMING - schema_cost - reserve - search_room
                 - sum(message_cost(m, encoding) for m in wire))
        label = source_tags.DESK_NOTE.strip()
        for i in reversed(displaced):
            content = wire[i]["content"]
            marked = ([{"type": "text", "text": label}, *content] if isinstance(content, list)
                      else label + "\n" + content)
            old = message_cost(wire[i], encoding)
            increase = message_cost({**wire[i], "content": marked}, encoding) - old
            if increase <= spare:
                wire[i]["content"] = marked
                spare -= increase
            else:
                spare += old
                del wire[i], selected[i]
    def restore_recent(used, spare):
        nonlocal cutoff, ids
        if used >= reserve or spare <= 0:
            return None
        # Restore only whole consecutive exchanges. Never repeat a covered
        # exchange or move a desk attachment again. Leave normal cache steps alone.
        start = cutoff
        covered = getattr(owner.summary, "covers", 0) if summary else 0
        while start:
            exchange = targets[start - 1]
            if exchange <= covered or wire_costs[exchange] > spare:
                break
            spare -= wire_costs[exchange]
            start -= 1
        if start == cutoff:
            return None
        cutoff = start
        kept.update(targets[start:])
        selected[:] = [m for m in messages if m.get("_window_exchange") is None
                       or m["_window_exchange"] in kept]
        wire[:] = provider_messages(selected)
        if summary:
            wire[0]["content"] += "\n\n" + summary
        ids = tuple(mid for m in selected for mid in m.get("_window_ids", ()))
        since = min((m["_window_created_at"] for m in selected if "_window_created_at" in m),
                    default=None)
        return ids, since

    # A second (awareness) pass can only shrink the first pass. Desk material
    # already relocated or labelled cannot simply be spliced back into place.
    can_restore = reserve and cutoff and not (second or moved or displaced)
    memory_tokens, search_tokens = _add_recall(
        wire, selected, ids, limit, schema, encoding, builtin,
        verbatim_since=verbatim_since, search_room=search_room,
        reclaim=restore_recent if can_restore else None)
    if deferred is not None and deferred._still_current():
        deferred.schedule_omitted(targets[:min(planned, cutoff)], summary_cap,
                                  steady_encoding, steady_verbatim)
    return PromptHistory(owner.conversation_id, wire, ids,
                         plan=(tuple(targets), cutoff, summary, False),
                         memory_tokens=memory_tokens, search_tokens=search_tokens)


def _stepped_start(need, end):
    """The first kept exchange (an index into the chat's exchanges, oldest
    first), moved forward only on multiples of HISTORY_START_STEP. Dropping
    one old exchange per reply changed the line right after the instructions
    on most replies, so her built-in model re-read everything after them
    (live run 5: ~6k of ~12k tokens on half the replies). Old exchanges are
    only appended to, so the multiples stay put from reply to reply."""
    if need <= 0 or HISTORY_START_STEP <= 1:
        return need
    stepped = math.ceil(need / HISTORY_START_STEP) * HISTORY_START_STEP
    # Near the newest lines the exact start wins: a step never leaves fewer
    # than one step's worth of exchanges.
    return stepped if end - stepped >= HISTORY_START_STEP else need


def encoding_for(client):
    base = str(getattr(client, "openai_api_base", None) or "")
    model = str(getattr(client, "model_name", "") or "")
    host = (urlsplit(base).hostname or "").lower()
    if host == "api.openai.com":
        model = model.strip().lower()
        name = model.removeprefix("openai/")
        warm_tokenizer(name)
        return _encodings.get(name) or _calibrated(base, model)
    if not host:
        return None
    model = model.strip()
    if getattr(client, "_amadeus_builtin", False):
        import builtin_server
        # The built-in alias stays constant when Settings loads another GGUF.
        caps = local_server_caps.builtin_capabilities(builtin_server.status())
        return _LocalTokenizer(_server_root(base), (model, *caps["identity"]))
    # Only configured servers with compatible metadata get raw text at /tokenize.
    with _metadata_lock:
        _, props, _ = _metadata.get(_local_metadata_key(base, model), (0, None, None))
    # Counting on a model that is not loaded would make its server load it.
    if _local_context(props) and not props.get("not_loaded"):   # an expired answer still names the right tokenizer
        profile = local_server_caps.profile(model, props, listed=local_listing(base, model, props))
        if profile["tokenize"]:
            # Counts stay valid until another model or build answers here.
            identity = (model, *(str(props.get(k) or "") for k in ("model_alias", "model_path", "build_info")),
                        _local_context(props))
            return _LocalTokenizer(_server_root(base), identity,
                                   model if profile["engine"] == "basalt" or props.get("routed") else None)
    return _calibrated(base, model)


def _calibrated(base, model):
    saved = token_calibration.profile(base, model)
    return _CalibratedEstimate(*saved) if saved else None


def reset_on_context_error(client, error):
    """Discard only the affected model on a provider context rejection."""
    code = str(getattr(error, "code", "") or "").lower()
    reason = str(error).lower()
    markers = ("context_length_exceeded", "maximum context length", "context window exceeded",
               "prompt is too long", "prompt too long", "exceeds the context window")
    if (code in ("context_length_exceeded", "context_window_exceeded", "prompt_too_long")
            or ("input token count" in reason and "exceeds" in reason)
            or any(marker in reason for marker in markers)):
        token_calibration.invalidate(str(getattr(client, "openai_api_base", "") or ""),
                                     str(getattr(client, "model_name", "") or ""))


def learns_from_replies(encoding):
    """True when this plan used the character guess (no exact counter)."""
    return encoding is None or isinstance(encoding, _CalibratedEstimate)


def _text_only(message):
    content = message.get("content")
    return not isinstance(content, list) or all(
        isinstance(part, dict) and part.get("type") == "text" for part in content)


def reply_reports_mark():
    """How many model-call reports this thread holds before a reply call."""
    return len(getattr(timing._local, "reports", None) or ())


def learn_from_reports(client, wire, schema, mark):
    """After a reply call on a connection without a token counter: learn from
    the prompt tokens the service reported for it (timing's per-thread call
    reports). Best effort: never fails the reply."""
    try:
        reports = getattr(timing._local, "reports", None) or []
        new = reports[mark:] if len(reports) >= mark else reports
        cloud = [r for r in new if r.get("kind") == "cloud" and r.get("prompt")]
        # Exactly one call: a reply that made several (a retry with other
        # settings) cannot say which prompt the count belongs to.
        if len(cloud) == 1:
            learn_from_reply(client, wire, schema, cloud[0]["prompt"])
    except Exception:  # noqa: BLE001 - learning is optional
        pass


def learn_from_reply(client, wire, schema, real_prompt_tokens):
    """Teach token_calibration from one text-only reply: the plain character
    guess for what was sent against the prompt tokens the service reported."""
    if not real_prompt_tokens or not wire or not all(
            isinstance(m, dict) and _text_only(m) for m in wire):
        return
    guess = REQUEST_FRAMING + sum(message_cost(m) for m in wire)
    texts = [json.dumps(schema, ensure_ascii=False)] if schema else []
    if schema:
        guess += count_text(texts[0]) + MESSAGE_FRAMING
    for message in wire:
        content = message.get("content")
        texts.extend(part.get("text") or "" for part in content) if isinstance(content, list) \
            else texts.append(str(content or ""))
        fields = {k: v for k, v in message.items() if k not in ("content", "role")}
        if fields:
            texts.append(json.dumps(fields, ensure_ascii=False))
    other = sum(_guess_parts(text)[1] for text in texts)
    base = str(getattr(client, "openai_api_base", None) or "")
    model = str(getattr(client, "model_name", "") or "").strip().lower()
    mix = token_calibration.composition(texts)
    saved = token_calibration.profile(base, model)
    estimated = guess
    if saved:
        counter = _CalibratedEstimate(token_calibration.adjusted(*saved, mix), fitted=True)
        estimated = REQUEST_FRAMING + sum(message_cost(m, counter) for m in wire)
        if schema:
            estimated += count_text(texts[0], counter) + MESSAGE_FRAMING
    token_calibration.record(base, model, guess - other, other, real_prompt_tokens,
                             mix=mix, estimated=estimated)
