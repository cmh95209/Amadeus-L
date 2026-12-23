"""CharacterMemory sidecar for Amadeus - standalone local memory service.

Runs the vendored charactermemory library (0.1.2, see lib/ and
LICENSE-NOTE.md) as its own local HTTP process, exactly like GPT-SoVITS.
The backend mirrors eligible dialogue to /save and requests memory via
/context. Greetings can read context without being mirrored.

Design decisions:
- The app owns reply generation. This service learns from mirrored turns,
  renders memory context and provides embeddings for search and recall.
- Memories IN: character_info (lore RAG) + user_facts, episodic,
  user_summary, emotion, user_directives.
- Memories OUT: world, knowledge graph, calendar (user decisions).
- Learning defaults to the main model. See _learning_mode and
  _learning_provider for helper overrides and the ChatGPT bridge path.
  For compatible local servers the client can disable thinking via
  chat_template_kwargs when the server accepts it (required where
  supported - the thinking budget otherwise truncates the extraction
  JSON); servers that reject the parameter get one plain retry (mirrors
  the app's maybe_strip_rejected_params). The LLM is NOT required at
  startup: context serving is pure local retrieval. The learning worker
  waits for an available local model and retries failed jobs independently.
- Embeddings: Qwen3-Embedding-0.6B runs in this process on the CPU.
- LAZY ENGINE (2026-10-07, launch #4 in the 18 GB test box): the HTTP
  surface comes up in seconds; the heavy memory engine (16-bit embedder
  + persisted lore cache + extraction state, a few GB of load-time peak)
  builds in a BACKGROUND thread after a short stagger (default 30 s,
  CM_ENGINE_DELAY_SECONDS). While it loads, /context returns the
  no-memory baseline and /save queues up to _SAVE_QUEUE_MAX turns.
  Overflow discards the oldest pending entries. On a RAM-constrained machine
  that staggering keeps the sidecar's load peak out of the moment the
  voice engine is loading, which is when the box exhausts its memory
  (launch #4: the voice engine was killed mid-synthesis - WinError 1450 -
  while the sidecar loaded its model at the same time). If the load
  still fails for lack of memory the process exits and the launcher's
  retry loop restarts it (self-heal).
- Data dir: backend/data/character_memory/ (its own SQLite + indexes; user
  data, git-ignored). The app's memory.db is NEVER opened by this process -
  it only receives mirrored turns over HTTP.
- Port 9870 (not 8080/8000/5050/9880/8888), bound to 127.0.0.1 only.
  Test/advanced overrides (every fresh install uses the defaults):
  CM_SIDECAR_PORT, CM_DATA_DIR, CM_ASSETS_DIR, CM_SEED_DIR,
  CM_SERVER_FILE, CM_MODEL_FILE, CM_KEY_FILE, CM_PRONOUNS_FILE,
  CM_ENGINE_DELAY_SECONDS, CM_BACKEND_URL, CM_BRIDGE_SECRET_FILE.

Endpoints:
  GET  /health
  POST /save     {chat_id, role, content, user?, title?, occurred_at?}
  GET  /context?chat_id=...&user=...&exclude_chat_id=...
       -> rendered memory block ("" if empty). exclude_chat_id drops memories
          learned FROM that conversation (two-tier memory: the active
          conversation is already in the app's prompt, so recalling it would
          double-inject its facts).
  POST /extract  (optional chat_id)    -> flush pending learning now
  GET  /memories                       -> per-memory rows (inspection)

Run: started by the launcher (first run creates venv/ and pip-installs
requirements.txt); or directly: venv/Scripts/python.exe cm_sidecar.py
"""
import importlib.util
import json, math, os, random, re, shutil, sys, threading, time, urllib.request
from collections import OrderedDict
from contextvars import ContextVar
from datetime import datetime
from typing import Optional
from urllib.error import HTTPError
from urllib.parse import quote

# ============================== TUNABLES =====================================
EMBED_MAX_TEXTS = 64
EMBED_MAX_CHARS = 2000
TRANSCRIPT_EMBED_MAX_TEXTS = 4
EMBED_ADMISSION_MAX_SECONDS = 30.0
REPLY_BACKGROUND_WAIT_SECONDS = 2.0
# Background /embed requests this small (the app's mention judge: two reply
# lines + a few note lines) wait up to EMBED_BACKGROUND_WAIT_SECONDS for a gap
# between transcript batches instead of answering "busy" at once (live
# 2026-12-12: busy on 102/114 judge checks). Foreground work still goes first.
EMBED_BACKGROUND_SMALL_TEXTS = 4
EMBED_BACKGROUND_SMALL_CHARS = 1200
EMBED_BACKGROUND_WAIT_SECONDS = 8.0
EMBED_MODEL = "Qwen/Qwen3-Embedding-0.6B"
EMBED_FORMAT = 1  # Bump when the encoding or wire representation changes.
EMBED_CACHE_SIZE = 64           # bounded LRU of query vectors (~256 KB RAM)
EMBED_CACHE_MAX_BATCH = 4       # do not evict hot query vectors on large doc batches
VERBATIM_MARGIN_SECONDS = 120.0 # grace window for legacy active-tab rows matched by time
CAPTION_QUERY_WEIGHT_DEFAULT = 0.6  # lower weight for visual caption vs typed query
PROMPT_SECTION_ORDER = (
    "user_summary",
    "user_directives",
    "user_facts",
    "episodic",
    "emotion",
    "character_info",
    "conversation_events",
    "heartbeat",
    "world",
    "calendar",
    "knowledge_graph",
    "dialogue_style",
)
# =============================================================================

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, "lib"))   # vendored character_memory 0.1.2

def _backend_module(name):
    """One stdlib-only backend module by path. The backend folder itself stays
    off sys.path: its other modules need the app's own Python packages."""
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(PROJECT_ROOT, "backend", name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module   # local_reasoning imports local_server_caps
    spec.loader.exec_module(module)
    return module


# The same rules as the app for local engines and models that always think.
local_server_caps = _backend_module("local_server_caps")
local_reasoning = _backend_module("local_reasoning")

# Detached-process home defaults (WORKING_BRIEF 2026-09-30 gotcha b):
# processes spawned outside a full user session lack USERPROFILE/HOME, which
# breaks sentence-transformers' cache resolution.
# The fallback home is worked out for whoever runs it - never a fixed path.
def _fallback_home() -> str:
    for var in ("USERPROFILE", "HOME"):
        if os.environ.get(var):
            return os.environ[var]
    if os.environ.get("HOMEDRIVE") and os.environ.get("HOMEPATH"):
        return os.environ["HOMEDRIVE"] + os.environ["HOMEPATH"]
    if os.environ.get("USERNAME"):
        return os.path.join(os.environ.get("SystemDrive", "C:") + os.sep,
                            "Users", os.environ["USERNAME"])
    # Last resort: the profile folder this project was installed under.
    parts = os.path.abspath(HERE).split(os.sep)
    if len(parts) > 2 and parts[1].lower() == "users":
        return os.sep.join(parts[:3])
    return os.path.expanduser("~")


_HOME = _fallback_home()
os.environ.setdefault("USERPROFILE", _HOME)
os.environ.setdefault("HOME", _HOME)
os.environ.setdefault("LOCALAPPDATA", os.path.join(_HOME, "AppData", "Local"))
# Low-RAM machines (e.g. the 18 GB test sandbox): the math libraries
# (OpenBLAS/OMP/MKL, used by numpy + the in-process embedder) default to one
# thread PER CPU CORE, and the per-thread buffers exhaust memory while the
# 0.6 B embedder loads - the sidecar died at startup on the fresh-box run
# (2026-10-07). Four threads is plenty for its workload; setdefault lets a
# tuned environment override.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")
os.environ.setdefault("OMP_NUM_THREADS", "4")
os.environ.setdefault("MKL_NUM_THREADS", "4")

HOST = "127.0.0.1"
PORT = int(os.environ.get("CM_SIDECAR_PORT", "9870"))
USER_ID = "the user"
EXTRACT_INTERVAL = 10               # learn after every N new user turns
EXTRACT_QUIET_S = 30.0              # wait for a short quiet pause before automatic learning
EXTRACT_BUSY_COOLDOWN_S = 60.0      # pause automatic learning briefly after a 429/503
DATA_DIR = os.environ.get("CM_DATA_DIR") or \
    os.path.join(PROJECT_ROOT, "backend", "data", "character_memory")
ASSETS = os.environ.get("CM_ASSETS_DIR") or os.path.join(HERE, "assets", "Amadeus")
SEED_DIR = os.environ.get("CM_SEED_DIR") or os.path.join(HERE, "seed_index")
# Persona blurb for the memory extractor (2026-10-05, decision D7): without it
# the extractor prompt knows only the character's NAME, so extracted memories
# can attribute Amadeus's role to Kurisu. Works with lore recall OFF.
PERSONA_BLURB = (
    "Amadeus is an AI assistant built on the memories and personality of "
    "Makise Kurisu, a young neuroscientist. She is a separate individual from "
    "Kurisu: Kurisu is her source - the person she was built from - not the "
    "person she is. In these conversations the user is talking to Amadeus; "
    "Kurisu is only ever referenced as her source."
)
# LLM target: the app's own settings (same files the backend reads), so
# the sidecar always follows whatever server/model the app talks to.
SERVER_FILE = os.environ.get("CM_SERVER_FILE") or os.path.join(PROJECT_ROOT, "backend", "llm_server.txt")
MODEL_FILE = os.environ.get("CM_MODEL_FILE") or os.path.join(PROJECT_ROOT, "backend", "data", "llm_model.txt")
KEY_FILE = os.environ.get("CM_KEY_FILE") or os.path.join(PROJECT_ROOT, "backend", "data", "api_key.txt")
BACKEND_URL = os.environ.get("CM_BACKEND_URL") or "http://127.0.0.1:5050"
BRIDGE_SECRET_FILE = os.environ.get("CM_BRIDGE_SECRET_FILE") or os.path.join(
    os.path.dirname(KEY_FILE), "memory_bridge.secret")
LLM_MODE_FILE = os.path.join(os.path.dirname(KEY_FILE), "local_llm.json")
# The user's pronouns, set in the app's Settings (2026-10-16; '' = not set).
# Read once when the engine is built, so a change applies after a sidecar
# restart; memories already stored are not rewritten.
PRONOUNS_FILE = os.environ.get("CM_PRONOUNS_FILE") or os.path.join(PROJECT_ROOT, "backend", "data", "user_pronouns.txt")


def _persona_with_pronouns() -> str:
    """PERSONA_BLURB plus the user's pronouns when set, so the extractor
    writes memories about the user with them instead of guessing."""
    try:
        pronouns = open(PRONOUNS_FILE, encoding="utf-8").read().strip()
    except OSError:
        pronouns = ""
    if not pronouns:
        return PERSONA_BLURB
    return PERSONA_BLURB + f" The user uses {pronouns} pronouns; use them when writing about the user."


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, flush=True)


def _read_app_llm():
    """(server, model, key) from the app's own config files. Defaults only
    if a file is missing/empty - the app always writes them, so this is
    belt-and-braces."""
    def _read(path, default):
        try:
            v = open(path, encoding="utf-8").read().strip()
            return v or default
        except OSError:
            return default
    # Defaults only if a file is missing/empty - the app always writes them, so
    # this is belt-and-braces. The server guess is the standard local-LLM
    # loopback; the MODEL and KEY must NOT guess a specific name/key (2026-10-07:
    # the dev machine's model name leaked into fresh-install logs) - unset stays
    # unset, and every consumer below says "not configured" instead.
    return (_read(SERVER_FILE, "http://127.0.0.1:8080/v1"),
            _read(MODEL_FILE, ""),
            _read(KEY_FILE, ""))


def _connection_id():
    """The connection in use (mirror of backend/connection_memory.py)."""
    try:
        with open(LLM_MODE_FILE, encoding="utf-8-sig") as f:
            if json.load(f).get("mode") == "chatgpt":
                return "chatgpt"
    except (OSError, ValueError, AttributeError, RecursionError):
        pass
    try:
        with open(SERVER_FILE, encoding="utf-8-sig") as f:
            server = f.read().strip().lower().rstrip("/")
    except OSError:
        server = ""
    if not server:
        return "auto"
    return "vertex" if "aiplatform.googleapis.com" in server else server


def _choice_for_connection(raw):
    """The helper chosen on this connection (mirror of helper_llm.load_raw)."""
    connection = _connection_id()
    saved = raw.get("by_connection")
    own = saved.get(connection) if isinstance(saved, dict) else None
    if isinstance(own, dict):
        return own
    if (raw.get("connection") in (None, "", connection)
            or raw.get("mode") in ("builtin", "custom_server")):
        return raw
    return {}


def _read_helper_llm():
    """Read backend/data/helper_llm.json (mirror of backend/helper_llm.py)."""
    path = os.path.join(os.path.dirname(KEY_FILE), "helper_llm.json")
    try:
        with open(path, encoding="utf-8-sig") as f:
            raw = json.load(f)
    except (OSError, ValueError, TypeError):
        return {"mode": "same", "model": "", "server_url": "", "api_key": ""}
    if not isinstance(raw, dict):
        return {"mode": "same", "model": "", "server_url": "", "api_key": ""}
    raw = _choice_for_connection(raw)
    mode = str(raw.get("mode") or "same").strip().lower()
    if mode not in ("same", "provider_model", "builtin", "custom_server"):
        mode = "same"
    return {
        "mode": mode,
        "model": str(raw.get("model") or "").strip(),
        "server_url": str(raw.get("server_url") or "").strip().rstrip("/"),
        "api_key": str(raw.get("api_key") or "").strip(),
    }


def _learning_mode():
    # The selection is saved atomically by the app and remains readable even
    # if the ChatGPT bridge is offline. Only a missing legacy file means custom.
    try:
        with open(LLM_MODE_FILE, encoding="utf-8-sig") as f:
            config = json.load(f)
    except FileNotFoundError:
        main_mode, config = "custom", {}
    except (OSError, ValueError, RecursionError):
        return "paused", {}
    else:
        if not isinstance(config, dict):
            return "paused", {}
        main_mode = config.get("mode", "custom")

    if main_mode == "builtin":
        return "builtin", config
    helper_fn = globals().get("_read_helper_llm")
    helper = helper_fn() if callable(helper_fn) else {"mode": "same"}
    hmode = helper.get("mode", "same")
    if hmode == "builtin":
        return "builtin", config
    if hmode == "custom_server":
        return "custom", config
    return main_mode, config


# How long the main model stands in before a missing helper is tried again.
HELPER_RECHECK_S = 600
HELPER_RECHECK_LOCAL_S = 60
_missing_helper = {}     # {(server, model): when to try it again}


def _helper_is_missing(settings):
    """This helper is not on the main server: learn with the main model for
    now. False when `settings` already are the main model's."""
    server, model, _ = settings
    if (_learning_mode()[0] != "custom" or _read_helper_llm()["mode"] != "provider_model"
            or model == _read_app_llm()[1]):
        return False
    _missing_helper[(server, model)] = time.monotonic() + (
        HELPER_RECHECK_LOCAL_S if _is_local_host(server) else HELPER_RECHECK_S)
    log("helper model is not on this server - learning with the main model for now")
    return True


def _says_model_missing(exc):
    status = getattr(exc, "status_code", None)
    text = str(exc).lower()
    return status in (400, 404) and ("no endpoints found for " in text or "model" in text and any(
        word in text for word in ("not found", "not a valid model", "invalid model", "model_not_found",
                                  "does not exist", "no such model", "unknown model")))


def _learning_provider():
    mode, config = _learning_mode()
    helper_fn = globals().get("_read_helper_llm")
    helper = helper_fn() if callable(helper_fn) else {"mode": "same"}
    hmode = helper.get("mode", "same")
    if mode == "builtin":
        port = config.get("port", 8091)
        if type(port) is int and 0 < port <= 65535:
            return f"http://127.0.0.1:{port}/v1", "amadeus-builtin", ""
        raise LearningUnavailable()
    if mode == "custom":
        if hmode == "custom_server":
            url = helper.get("server_url") or ""
            model = helper.get("model") or ""
            if url and model:
                return url, model, helper.get("api_key") or ""
            raise LearningUnavailable()
        server, model, key = _read_app_llm()
        if hmode == "provider_model" and helper.get("model"):
            hm = helper["model"]
            if "aiplatform.googleapis.com" in server and "/" not in hm:
                hm = "google/" + hm
            if _missing_helper.get((server, hm), 0) <= time.monotonic():
                model = hm
        return server, model, key
    raise LearningUnavailable()


def _is_local_host(server: str) -> bool:
    """True for localhost / private-LAN addresses (the same rule as the app
    backend's llm.py). Such servers usually take no key at all, so an EMPTY
    key may send the same placeholder the app sends (llm.py, "unsloth").
    Cloud addresses are the rest - they need a real key."""
    netloc = server.split("//", 1)[-1].split("/")[0].lower()
    host = netloc[1:].split("]")[0] if netloc.startswith("[") else netloc.split(":")[0]
    if not host or host == "localhost" or host.endswith(".local"):
        return bool(host)
    try:
        import ipaddress
        # Every private range: 10/8, 172.16/12 (Docker, WSL, some routers),
        # 192.168/16, loopback, link-local, IPv6 private.
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    return bool(addr.is_private or addr.is_loopback or addr.is_link_local)


def llm_ready(server, model, key, timeout=5.0, *, raise_auth=False):
    """Read-only /models probe (the app does the same in test_server). True
    only when the server answers AND the configured model is actually
    loaded - the guard that prevents hitting a downloaded-but-not-loaded
    model (the 2026-09-26 crash incident).

    A local / LAN / custom server needs no key: with an EMPTY key the probe
    sends the same placeholder the app sends (llm.py, "unsloth") and stands
    on its own. A cloud address (and Vertex's aiplatform host) still needs
    a real key - without one it is never "ready" and learning stays paused.
    """
    if not model:
        return False, []
    if "aiplatform.googleapis.com" in server:
        # Google Vertex AI has no model list to ask; the app keeps a fresh
        # sign-in pass in the key file while Vertex is the chosen provider.
        return bool(key), ([model] if model else [])
    if not key and not _is_local_host(server):
        return False, []
    req = urllib.request.Request(server.rstrip("/") + "/models",
                                 headers={"Authorization": "Bearer " + (key or "unsloth")})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            loaded = [m["id"] for m in json.load(r)["data"]]
        return model in loaded, loaded
    except Exception as exc:
        if raise_auth and _is_auth_rejection(exc):
            raise
        return False, []


log("== amadeus charactermemory sidecar starting ==")
t_start = time.time()

# Light imports only: the HTTP surface below must come up in seconds. The
# heavy engine (torch + 16-bit embedder + lore cache) is built later in a
# background thread by _build_engine() - see the LAZY ENGINE note in the
# module docstring.
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from character_memory.llm.embedding_base import EmbeddingProvider
from character_memory.llm.openai_client import OpenAICompatibleLLM
from character_memory.config import LLMConfig
from character_memory.memory.learning_jobs import LearningJobs, LearningUnavailable, UNAVAILABLE_DELAY
from transcript_embed_jobs import EmbeddingAdmission, EmbedJobSlot

# Engine state (see _build_engine). The 30 s stagger keeps the engine's
# load-time peak out of the window in which the voice engine is still
# loading (launch #4: simultaneous loads exhausted the 18 GB box); set
# CM_ENGINE_DELAY_SECONDS=0 to load as soon as possible.
_ENGINE_DELAY = float(os.environ.get("CM_ENGINE_DELAY_SECONDS", "30"))
_engine_lock = threading.Lock()
_engine_state = {"status": "pending", "ready": False, "seconds": None, "error": None}
store = None          # set by _build_engine
memories = None       # set by _build_engine
agent = None          # set by _build_engine
_emb = None           # set by _build_engine
_pending_saves = []   # /save turns that arrived while the engine loads
_queue_lock = threading.Lock()
_SAVE_QUEUE_MAX = 1000            # soft cap: the queue is a bridge, not a database
_queue_truncated = False


# Seconds spent in the embedder by the current thread (speed log: a recall's
# line says how much of its time was the embedder).
_embed_clock = threading.local()


_embed_admission = EmbeddingAdmission()
_transcript_embed_jobs = EmbedJobSlot(_embed_admission)


class STEmbedder(EmbeddingProvider):
    """In-process CPU embedder. NAME+MODULE MATTER: persisted lore indexes
    were built by __main__.STEmbedder (fingerprint-verified) so seeded
    indexes load without rebuild. Do not rename (module-level definition is
    part of the fingerprint)."""
    def __init__(self, model, bits):
        self._model = model
        config = getattr(getattr(model[0], "auto_model", None), "config", None)
        revision = getattr(config, "_commit_hash", None) or "default"
        self.wire_fingerprint = (
            f"{EMBED_MODEL}:{revision}:{bits}:{self.dim}:{model.max_seq_length}:{EMBED_FORMAT}"
        )
        self._cache: OrderedDict = OrderedDict()
        self._cache_lock = threading.Lock()

    @property
    def dim(self):
        return self._model.get_embedding_dimension()

    def _stack_vectors(self, vecs):
        try:
            import numpy as np
            return np.stack([v.copy() for v in vecs], axis=0).astype("float32")
        except ImportError:
            return [list(v) for v in vecs]

    def get_cached(self, texts):
        """Return stacked cached float32 vectors if every text is cached, else None."""
        if isinstance(texts, str):
            texts = [texts]
        else:
            texts = list(texts)
        if not texts or EMBED_CACHE_SIZE <= 0:
            return None
        with self._cache_lock:
            hits = []
            for t in texts:
                vec = self._cache.get(t)
                if vec is None:
                    return None
                self._cache.move_to_end(t)
                hits.append(vec)
        return self._stack_vectors(hits)

    def embed(self, texts):
        cached = self.get_cached(texts)
        if cached is not None:
            return cached
        with _embed_admission.encode():
            return self.encode(texts)

    def encode(self, texts):
        if isinstance(texts, str):
            texts = [texts]
        else:
            texts = list(texts)
        if not texts:
            return self._model.encode([], normalize_embeddings=True,
                                      batch_size=16, show_progress_bar=False).astype("float32")
        found = {}
        missing = []
        if EMBED_CACHE_SIZE > 0:
            with self._cache_lock:
                for t in texts:
                    if t in found:
                        continue
                    vec = self._cache.get(t)
                    if vec is not None:
                        self._cache.move_to_end(t)
                        found[t] = vec
                    else:
                        found[t] = None
                        missing.append(t)
        else:
            missing = list(dict.fromkeys(texts))
        if missing:
            t0 = time.time()
            try:
                encoded = self._model.encode(missing, normalize_embeddings=True,
                                             batch_size=16, show_progress_bar=False).astype("float32")
            finally:
                _embed_clock.seconds = getattr(_embed_clock, "seconds", 0.0) + time.time() - t0
            for t, vec in zip(missing, encoded):
                found[t] = vec
            if EMBED_CACHE_SIZE > 0 and len(missing) <= EMBED_CACHE_MAX_BATCH:
                with self._cache_lock:
                    for t, vec in zip(missing, encoded):
                        if len(t) <= EMBED_MAX_CHARS:
                            self._cache[t] = vec.copy()
                            self._cache.move_to_end(t)
                    while len(self._cache) > EMBED_CACHE_SIZE:
                        self._cache.popitem(last=False)
        return self._stack_vectors([found[t] for t in texts])


_REASONING_LEVELS = ("off", "low", "medium", "high")
_THINKING_BUDGETS = {"low": 512, "medium": 1024, "high": 2048}
_LOCAL_PROPS_TIMEOUT = 2.0
_LOCAL_PROPS_TTL = 60.0
_LOCAL_PROPS_RETRY = 5.0


def _learning_reasoning() -> str:
    """Learning follows the app's Settings -> Reasoning -> Translations level
    (MH 2026-10-20; default "off")."""
    try:
        path = os.path.join(os.path.dirname(KEY_FILE), "reasoning.json")
        with open(path, encoding="utf-8") as f:
            level = json.load(f).get("translations")
    except (OSError, ValueError, AttributeError):
        level = None
    return level if level in _REASONING_LEVELS else "off"


def _reasoning_body(server: str, level: str) -> dict:
    """The request fields for this level on this server (same rules as the
    app's llm.get_llm): local/LAN llama.cpp-style servers get the chat-template
    flag + a thinking budget; OpenRouter / Gemini get an effort, "minimal"
    for off (Gemini 3.8 Flash refuses to switch reasoning off completely)."""
    host = server.split("//", 1)[-1].split("/")[0].split(":")[0].lower()
    thinking = level != "off"
    if host in ("localhost", "127.0.0.1", "::1") or host.startswith(("192.168.", "10.", "172.16.")):
        body = {"chat_template_kwargs": {"enable_thinking": thinking}}
        if thinking:
            body["thinking_budget_tokens"] = _THINKING_BUDGETS[level]
        return body
    if "openrouter.ai" in server:
        return {"reasoning": {"effort": level if thinking else "minimal"}}
    if "aiplatform.googleapis.com" in server:
        return {"reasoning_effort": level if thinking else "low"}   # Vertex refuses "minimal"
    if "generativelanguage.googleapis.com" in server:
        return {"reasoning_effort": level if thinking else "minimal"}
    return {"reasoning_effort": level} if thinking else {"chat_template_kwargs": {"enable_thinking": False}}


# ---- 429 backoff (mirror of backend/cloud_retry.py BACKGROUND profile) ----
# The sidecar runs as its own process with its own venv and cannot import
# the backend's cloud_retry module, so it keeps its own copy of the small
# core, with its own constants. KEEP THE TWO IN SYNC. The rules (the
# sidecar is the BACKGROUND profile - it learns in the background and may
# wait much longer than her replies may; the app uses the FOREGROUND one):
#   * retry only a "busy" answer: HTTP 429 / 503 (or the text says so) -
#     never a daily-quota 429 (text with perday / per_day / "daily quota" /
#     "daily limit": waiting cannot bring it back) and never other errors
#     (a bad key, a schema 400, a dropped connection);
#   * local / LAN servers are never retried (the same host check as
#     _reasoning_body above, via _is_local_host): one attempt, as before;
#   * exponential backoff: first wait 5 s, doubling per try, one wait capped
#     at 60 s, at most 5 tries in total (the first call + 4 retries), and
#     the sum of all the waits capped at 180 s;
#   * each wait is drawn randomly to 50-100 % of its nominal size (full
#     jitter - spreads out the calls, never 0);
#   * a Retry-After header (seconds form) replaces the computed wait,
#     capped at 30 s, and still counts against the budget;
#   * the last error is re-raised for the learning queue to schedule.
_SIDECAR_RETRY_STATUSES = (429, 503)
_SIDECAR_BACKOFF_FIRST_S = 5.0
_SIDECAR_BACKOFF_FACTOR = 2.0
_SIDECAR_BACKOFF_MAX_S = 60.0
_SIDECAR_BACKOFF_TRIES = 5            # the last allowed try number
_SIDECAR_BACKOFF_BUDGET_S = 180.0     # total of all the waits
_SIDECAR_RETRY_AFTER_CAP_S = 30.0
_SIDECAR_JITTER = (0.5, 1.0)
_SIDECAR_RETRY_HINTS = ("429", "resource exhausted", "resource_exhausted",
                        "too many requests", "rate limit")
_SIDECAR_DAILY_QUOTA_HINTS = ("perday", "per_day", "daily quota", "daily limit")


def _sidecar_is_retryable(exc) -> bool:
    """True when the answer is a "busy" refusal (429/503 or its text) and
    NOT a daily-quota exhaustion or any other error."""
    text = str(exc).lower()
    if any(hint in text for hint in _SIDECAR_DAILY_QUOTA_HINTS):
        return False
    status = getattr(exc, "status_code", None)
    if status is None:
        code = getattr(exc, "code", None)
        status = code if isinstance(code, int) else None
    if isinstance(status, int):
        # A known status decides alone (a 400 mentioning "429" is not busy).
        return status in _SIDECAR_RETRY_STATUSES
    return any(hint in text for hint in _SIDECAR_RETRY_HINTS)


def _sidecar_retry_after(exc):
    """The server's Retry-After hint in seconds (capped), or None."""
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if headers is None:
        return None
    try:
        hint = headers.get("retry-after")
        if not hint:
            return None
        seconds = float(hint)
    except (TypeError, ValueError, AttributeError):
        return None
    if seconds < 0:
        return None
    return min(seconds, _SIDECAR_RETRY_AFTER_CAP_S)


def _sidecar_backoff_wait(attempt, exc) -> float:
    """The wait (seconds) before retry number `attempt` (the first failed
    call is attempt 1): the Retry-After hint when given, else 50-100 % of
    the nominal 5 s x 2^(attempt-1), capped at 60 s."""
    hint = _sidecar_retry_after(exc)
    if hint is not None:
        return hint
    nominal = min(_SIDECAR_BACKOFF_FIRST_S
                  * (_SIDECAR_BACKOFF_FACTOR ** (attempt - 1)),
                  _SIDECAR_BACKOFF_MAX_S)
    lo, hi = _SIDECAR_JITTER
    return random.uniform(lo, hi) * nominal


_last_busy_at = 0.0


def _sidecar_call_with_backoff(fn, *, sleep=time.sleep, label=None):
    """Call ``fn()``; on a retryable "busy" error wait and try again until
    it succeeds, the try count or the wait budget is spent, or the error is
    not retryable (raised at once, unmarked). See the block header above."""
    global _last_busy_at
    budget = _SIDECAR_BACKOFF_BUDGET_S
    total = _SIDECAR_BACKOFF_TRIES
    spent = 0.0
    last_exc = None
    for attempt in range(1, total + 1):
        try:
            return fn()
        except Exception as exc:
            if not _sidecar_is_retryable(exc):
                raise
            _last_busy_at = time.monotonic()
            last_exc = exc
            if attempt == total:
                break  # no more tries may be started: never wait after the last one
            wait = _sidecar_backoff_wait(attempt, exc)
            if spent + wait > budget:
                break
            if label:
                log(f"[Amadeus-sidecar] {label} busy - waiting "
                    f"{wait:.1f} s, try {attempt + 1} of {total}")
            sleep(wait)
            spent += wait
    if label:
        log(f"[Amadeus-sidecar] {label} busy - giving up; learning "
            f"pauses and turns stay queued")
    raise last_exc


# ---- Vertex priority headers (mirror of backend/vertex_priority.py) -------
# The app's "Priority" switch (vertex_priority.txt in the app's data
# folder, next to the key file): when it is ON and the server is Google
# Vertex, the same two headers the app sends mark the learning calls as
# priority requests (Google serves them from its on-demand-priority
# capacity - fewer "busy" 429s, at a higher rate). Keep in sync with
# backend/vertex_priority.py: the file name and the two headers.
_SIDECAR_PRIORITY_FILE = "vertex_priority.txt"
_SIDECAR_PRIORITY_HEADERS = {
    "X-Vertex-AI-LLM-Request-Type": "shared",
    "X-Vertex-AI-LLM-Shared-Request-Type": "priority",
}


def _sidecar_priority_on() -> bool:
    """The app's switch right now: "on" (case-insensitive) in the file
    next to the key file; missing or unreadable or anything else = off."""
    try:
        with open(os.path.join(os.path.dirname(KEY_FILE), _SIDECAR_PRIORITY_FILE),
                  encoding="utf-8") as f:
            value = f.read().strip().lower()
    except OSError:
        return False
    return value == "on"


_SIDECAR_TIER_FILE = "google_tier.json"
_SIDECAR_FLEX_HEADERS = {
    "X-Vertex-AI-LLM-Request-Type": "shared",
    "X-Vertex-AI-LLM-Shared-Request-Type": "flex",
}
_SIDECAR_REJECTED_TIERS: set[tuple[str, str, str]] = set()
_SIDECAR_TIER_REJECT_HINTS = (
    "service_tier", "servicetier", "x-vertex-ai-llm-shared-request-type",
    "shared-request-type", "flex", "priority",
)


def _sidecar_tier_rejected(server: str, model: str, tier: str) -> bool:
    if tier not in ("flex", "priority"):
        return False
    return (server.rstrip("/").lower(), (model or "").strip().lower(), tier) in _SIDECAR_REJECTED_TIERS


def _sidecar_note_tier_rejected(server: str, model: str, tier: str) -> None:
    if tier in ("flex", "priority"):
        _SIDECAR_REJECTED_TIERS.add((server.rstrip("/").lower(), (model or "").strip().lower(), tier))


def _sidecar_is_tier_rejection(exc) -> bool:
    if getattr(exc, "status_code", None) not in (400, 422):
        return False
    msg = str(exc or "").lower()
    return any(h in msg for h in _SIDECAR_TIER_REJECT_HINTS)


def _sidecar_background_tier() -> str:
    """Background service tier from google_tier.json (defaults to 'flex')."""
    path = os.path.join(os.path.dirname(KEY_FILE), _SIDECAR_TIER_FILE)
    try:
        with open(path, encoding="utf-8-sig") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            tier = str(raw.get("background") or "").strip().lower()
            if tier in ("standard", "flex", "priority"):
                return tier
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError):
        pass
    return "flex"


def _sidecar_vertex_native_flex_url(server: str, model: str) -> Optional[str]:
    """Convert a Vertex OpenAI-compat endpoint URL into its native :generateContent URL."""
    m = re.search(r"/projects/([^/]+)/locations/([^/]+)/", str(server or ""))
    if not m:
        return None
    proj, loc = m.group(1), m.group(2)
    short = str(model or "").strip()
    if short.startswith("google/"):
        short = short[len("google/"):]
    if not short:
        return None
    host = "aiplatform.googleapis.com" if loc == "global" else f"{loc}-aiplatform.googleapis.com"
    return f"https://{host}/v1/projects/{proj}/locations/{loc}/publishers/google/models/{short}:generateContent"


def _sidecar_call_vertex_native_flex(
    server: str, api_key: str, model: str, messages: list,
    *, temperature: float, max_tokens: Optional[int], level: str,
):
    """Run a sidecar Vertex Flex call via native :generateContent (Vertex rejects
    Flex on /chat/completions). Returns (text, usage_dict) or None to fall back."""
    url = _sidecar_vertex_native_flex_url(server, model)
    if not url:
        return None
    sys_parts = []
    contents = []
    for msg in messages:
        role = str(msg.get("role") or "user")
        content = msg.get("content") or ""
        text = content if isinstance(content, str) else str(content)
        if role == "system":
            if text.strip():
                sys_parts.append({"text": text})
        else:
            g_role = "model" if role == "assistant" else "user"
            if contents and contents[-1]["role"] == g_role:
                contents[-1]["parts"].append({"text": text})
            else:
                contents.append({"role": g_role, "parts": [{"text": text}]})
    if not contents:
        return None
    payload: dict = {"contents": contents}
    if sys_parts:
        payload["systemInstruction"] = {"parts": sys_parts}
    gen_cfg: dict = {}
    if temperature is not None:
        gen_cfg["temperature"] = float(temperature)
    if max_tokens:
        gen_cfg["maxOutputTokens"] = int(max_tokens)
    if level in ("low", "medium", "high"):
        gen_cfg["thinkingConfig"] = {"thinkingLevel": level.upper()}
    elif level == "off":
        gen_cfg["thinkingConfig"] = {"thinkingLevel": "LOW"}
    if gen_cfg:
        payload["generationConfig"] = gen_cfg

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        **_SIDECAR_FLEX_HEADERS,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=600.0) as resp:
            status = int(getattr(resp, "status", 200))
            raw_body = resp.read().decode("utf-8", errors="replace")
    except HTTPError as exc:
        status = int(getattr(exc, "code", 0) or 0)
        try:
            raw_body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            raw_body = str(exc)
        if status in (429, 503):
            err = RuntimeError(f"Vertex native Flex HTTP {status}: {raw_body[:200]}")
            err.status_code = status
            err.response = exc
            raise err
        if status in (400, 422):
            msg = raw_body.lower()
            if any(h in msg for h in _SIDECAR_TIER_REJECT_HINTS):
                _sidecar_note_tier_rejected(server, model, "flex")
        return None
    except Exception:
        return None
    if status != 200:
        return None
    try:
        data = json.loads(raw_body)
    except ValueError:
        return None
    cands = data.get("candidates") or []
    parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought"))
    usage = data.get("usageMetadata") or {}
    report = None
    if isinstance(usage, dict) and "promptTokenCount" in usage:
        report = {
            "usage": {
                "prompt_tokens": usage.get("promptTokenCount"),
                "completion_tokens": (usage.get("candidatesTokenCount") or 0) + (usage.get("thoughtsTokenCount") or 0),
                "prompt_tokens_details": {"cached_tokens": usage.get("cachedContentTokenCount") or 0},
            }
        }
    return text, report


def _sidecar_tier_headers(server: str, model: str = "") -> dict:
    """Vertex AI service-tier headers for background sidecar learning."""
    if "aiplatform.googleapis.com" not in server:
        return {}
    tier = _sidecar_background_tier()
    rej_fn = globals().get("_sidecar_tier_rejected")
    if callable(rej_fn) and rej_fn(server, model, tier):
        return {}
    if tier == "priority":
        return dict(_SIDECAR_PRIORITY_HEADERS)
    if tier == "flex":
        return dict(_SIDECAR_FLEX_HEADERS)
    return {}


def _sidecar_tier_body(server: str, model: str = "") -> dict:
    """Gemini Developer API service_tier body field for background sidecar learning."""
    if "generativelanguage.googleapis.com" not in server:
        return {}
    tier = _sidecar_background_tier()
    rej_fn = globals().get("_sidecar_tier_rejected")
    if callable(rej_fn) and rej_fn(server, model, tier):
        return {}
    return {"service_tier": tier} if tier in ("flex", "priority") else {}


def _sidecar_priority_headers(server: str) -> dict:
    """The two priority headers, only when the switch is on AND the server
    is Google Vertex (the aiplatform host); anything else - and the switch
    off - gets none (other providers would only be confused by them)."""
    if "aiplatform.googleapis.com" not in server:
        return {}
    return dict(_SIDECAR_PRIORITY_HEADERS) if _sidecar_priority_on() else {}


_SIDECAR_JOB: ContextVar[str] = ContextVar("amadeus_sidecar_job", default="sidecar_extract")


def _sidecar_provider_name(server: str, mode: str = "custom", local_budget_field: str = "") -> str:
    if mode == "chatgpt":
        return "chatgpt"
    if mode == "builtin":
        return "builtin"
    s = str(server or "").lower()
    if "aiplatform.googleapis.com" in s:
        return "vertex"
    if "generativelanguage.googleapis.com" in s:
        return "gemini"
    if "openrouter.ai" in s:
        return "openrouter"
    if "api.openai.com" in s:
        return "openai"
    if _is_local_host(server):
        return "ninfer" if local_budget_field == "thinking_budget" else "local"
    return "custom"


def _sidecar_usage_counts(resp) -> tuple[Optional[int], Optional[int], Optional[int]]:
    """Extract (in_tokens, reused_tokens, out_tokens) from OpenAI or llama-server response."""
    try:
        data = resp if isinstance(resp, dict) else resp.model_dump()
    except Exception:
        data = {}
    if isinstance(data, dict):
        t = data.get("timings")
        if isinstance(t, dict) and "prompt_n" in t:
            new = t.get("prompt_n")
            reused = t.get("cache_n")
            wrote = t.get("predicted_n")
            if new is not None and reused is not None:
                return int(new) + int(reused), int(reused), (int(wrote) if wrote is not None else None)
        u = data.get("usage")
        if isinstance(u, dict) and "prompt_tokens" in u:
            details = u.get("prompt_tokens_details") or {}
            cached = details.get("cached_tokens") if isinstance(details, dict) else None
            return (
                int(u["prompt_tokens"]) if u.get("prompt_tokens") is not None else None,
                int(cached) if cached is not None else None,
                int(u["completion_tokens"]) if u.get("completion_tokens") is not None else None,
            )
    return None, None, None


def _log_sidecar_call(*, job: str, provider: str, in_tok, reused_tok, out_tok,
                      thinking: str, elapsed_s: float, error_kind: Optional[str] = None) -> None:
    try:
        in_s = str(in_tok) if in_tok is not None else "-"
        reused_s = str(reused_tok) if reused_tok is not None else "-"
        out_s = str(out_tok) if out_tok is not None else "-"
        line = (
            f"LLM call: job={job} provider={provider} in={in_s} reused={reused_s} "
            f"out={out_s} think={thinking or 'off'} time={max(0.0, float(elapsed_s)):.2f}s resent=0"
        )
        if error_kind:
            line += f" err={error_kind}"
        log(line)
    except Exception:
        pass


class NonThinkingLLM(OpenAICompatibleLLM):
    """Their client + Amadeus's reasoning extra_body (the app's Translations
    level, default off). Thinking off matters where the server accepts it
    (unbudgeted thinking truncated the extraction JSON); servers that REJECT the parameter
    (HTTP 400/422 - foreign local servers, cloud) get one plain retry,
    mirroring the app's maybe_strip_rejected_params.

    The openai client's own retry-with-backoff is switched off
    (max_retries=0) so the 429 waits are Amadeus's own - one budget, not
    the SDK's budget plus ours: on a CLOUD server a "busy" answer (429/503)
    gets the 429 backoff block above instead; local / LAN servers keep one
    plain attempt. When the app's "Priority" switch is on and the server is
    Google Vertex, the request carries the two priority headers (the mirror
    block above)."""
    def __init__(self, config=None, **overrides):
        super().__init__(config, **overrides)
        # max_retries=0: the SDK retries nothing; the 429 backoff above is
        # Amadeus's (a shallow copy - the base class' client is untouched).
        self._client = self._client.with_options(max_retries=0)
        self._budget_field = "thinking_budget_tokens"   # names NInfer in the call log
        self._profile = local_server_caps.profile(self.config.model, None)
        self._profile_expires = 0.0

    def _local_profile(self) -> dict:
        """What this local server and model understand. A failed check keeps the
        last answer and asks again soon."""
        if time.monotonic() < self._profile_expires:
            return self._profile
        model = self.config.model
        root = self.config.base_url.rstrip("/").removesuffix("/v1")

        def read(url, key=None):
            # The same local-only, no-redirect transport used by the bridge.
            if key:
                url = urllib.request.Request(url, headers={"Authorization": "Bearer " + key})
            with _bridge_http.open(url, timeout=_LOCAL_PROPS_TIMEOUT) as response:
                data = json.load(response)
            return data if isinstance(data, dict) else {}

        def read_props(query=""):
            # The build identifier needs no credentials on most servers.
            try:
                return read(root + "/props" + query)
            except HTTPError as exc:
                if exc.code not in (401, 403) or not self.config.api_key:
                    raise
            return read(root + "/props" + query, self.config.api_key)

        def listing():
            # Names the engine when /props cannot, and the reasoning levels.
            try:
                return local_server_caps.catalog(read(
                    root + "/v1/models", self.config.api_key).get("data")).get(model)
            except Exception:
                return None

        props = {}
        try:
            try:
                props = read_props()
                if (local_server_caps.engine_of(props) == "basalt"
                        and props.get("model_alias") != model):
                    # Basalt shows its current model by default.
                    props = {"build_info": "basalt"}
                    props = read_props("?model=" + quote(model, safe=""))
            except HTTPError as exc:
                if exc.code not in (401, 403, 404, 405):
                    raise
                props = props or None   # unreadable: a fresh listing may stand in
        except Exception:
            self._profile_expires = time.monotonic() + _LOCAL_PROPS_RETRY
            return self._profile
        known = props is None or local_server_caps.engine_of(props) in local_server_caps.ENGINES
        self._profile = local_server_caps.profile(model, props, listed=listing() if known else None)
        self._budget_field = ("thinking_budget" if self._profile["engine"] == "ninfer"
                              else "thinking_budget_tokens")
        self._profile_expires = time.monotonic() + _LOCAL_PROPS_TTL
        return self._profile

    def chat(self, messages, *, temperature=None, max_tokens=None):
        level = _learning_reasoning()
        kw = dict(
            model=self.config.model, messages=messages,
            temperature=self.config.temperature if temperature is None else temperature,
            max_tokens=self.config.max_tokens if max_tokens is None else max_tokens,
        )
        if level != "off" and kw["max_tokens"]:
            # Thinking counts against the cap: keep the extraction's own room.
            kw["max_tokens"] += _THINKING_BUDGETS[level]
        server = self.config.base_url
        body = _reasoning_body(server, level)
        tier_body_fn = globals().get("_sidecar_tier_body")
        if callable(tier_body_fn):
            body.update(tier_body_fn(server, self.config.model))
        tier_hdrs_fn = globals().get("_sidecar_tier_headers")
        headers = (tier_hdrs_fn(server, self.config.model)
                   if callable(tier_hdrs_fn) else _sidecar_priority_headers(server))
        if headers:
            kw["extra_headers"] = headers

        def ensure_current_provider():
            # Recheck before sending, including retries after a model switch.
            current_server, current_model, current_key = _learning_provider()
            if (current_server, current_model, current_key or "unsloth") != (
                    server, self.config.model, self.config.api_key):
                raise LearningUnavailable()

        def attempt():
            if _is_local_host(server) and _learning_mode()[0] in ("custom", "builtin"):
                profile = self._local_profile()
                adapted = local_reasoning.adapt(body, level, profile)
                if level == "off" and profile["minimum"] and kw["max_tokens"]:
                    # It thinks a little even when off: keep the extraction's own room.
                    kw["max_tokens"] += local_reasoning.MINIMUM_BUDGET
                if adapted is not body:
                    body.clear()
                    body.update(adapted)
            # A connection can change while the capability probe is waiting.
            ensure_current_provider()
            # Vertex AI rejects Flex on /chat/completions; use native :generateContent instead.
            native_flex_fn = globals().get("_sidecar_call_vertex_native_flex")
            tier_fn = globals().get("_sidecar_background_tier")
            rej_fn = globals().get("_sidecar_tier_rejected")
            if ("aiplatform.googleapis.com" in server
                    and callable(native_flex_fn) and callable(tier_fn)
                    and tier_fn() == "flex"
                    and not (callable(rej_fn) and rej_fn(server, self.config.model, "flex"))):
                native_out = native_flex_fn(
                    server, self.config.api_key, self.config.model, messages,
                    temperature=kw["temperature"], max_tokens=kw["max_tokens"], level=level,
                )
                if native_out is not None:
                    return native_out
            try:
                return self._client.chat.completions.create(
                    extra_body=body, **kw)
            except Exception as e:
                if getattr(e, "status_code", None) not in (400, 422):
                    raise
                ensure_current_provider()
                is_tier_rej = globals().get("_sidecar_is_tier_rejection")
                had_tier = ("extra_headers" in kw) or ("service_tier" in body)
                if had_tier and callable(is_tier_rej) and is_tier_rej(e):
                    tier_now = _sidecar_background_tier()
                    note_rej = globals().get("_sidecar_note_tier_rejected")
                    if callable(note_rej):
                        note_rej(server, self.config.model, tier_now)
                    tier_free_kw = {k: v for k, v in kw.items() if k != "extra_headers"}
                    tier_free_body = {k: v for k, v in body.items() if k != "service_tier"}
                    try:
                        return self._client.chat.completions.create(
                            extra_body=tier_free_body, **tier_free_kw)
                    except Exception as e2:
                        if getattr(e2, "status_code", None) not in (400, 422):
                            raise
                        return self._client.chat.completions.create(**tier_free_kw)
                plain_kw = {k: v for k, v in kw.items() if k != "extra_headers"}
                return self._client.chat.completions.create(**plain_kw)

        t0 = time.monotonic()
        mode_now = _learning_mode()[0]
        job_var = globals().get("_SIDECAR_JOB")
        job_name = job_var.get() if job_var is not None else "sidecar_extract"
        err_kind = None
        resp = None
        try:
            if _is_local_host(server):
                # Local / LAN / built-in: exactly the old behaviour - one
                # attempt, no retry (a second copy would only slow the GPU).
                resp = attempt()
            else:
                resp = _sidecar_call_with_backoff(attempt)
            if isinstance(resp, tuple) and len(resp) == 2:
                text_out, report_dict = resp
                resp = report_dict
                return text_out or ""
            text = resp.choices[0].message.content or ""
            framed = (_is_local_host(server) and _learning_mode()[0] == "custom"
                      and self._profile["frames"])
            return local_server_caps.visible_text(text) if framed else text
        except Exception as exc:
            err_kind = type(exc).__name__
            raise
        finally:
            log_call = globals().get("_log_sidecar_call")
            if log_call is not None:
                counts_fn = globals().get("_sidecar_usage_counts")
                prov_fn = globals().get("_sidecar_provider_name")
                in_tok, reused_tok, out_tok = (
                    counts_fn(resp) if (resp is not None and counts_fn is not None) else (None, None, None)
                )
                prov = (
                    prov_fn(server, mode_now, getattr(self, "_budget_field", "") or "")
                    if prov_fn is not None
                    else "custom"
                )
                log_call(
                    job=job_name, provider=prov, in_tok=in_tok, reused_tok=reused_tok,
                    out_tok=out_tok, thinking=level, elapsed_s=time.monotonic() - t0,
                    error_kind=err_kind,
                )


class _NoBridgeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_bridge_http = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoBridgeRedirect())


class PlanBridgeError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code


def _bridge_request(*, timeout, messages=None):
    with open(BRIDGE_SECRET_FILE, encoding="ascii") as f:
        secret = f.read().strip()
    if not secret:
        raise PlanBridgeError(None, "Memory bridge secret is unavailable.")
    headers = {"X-Amadeus-Bridge": secret}
    data = None
    if messages is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps({"messages": messages}).encode("utf-8")
    req = urllib.request.Request(BACKEND_URL.rstrip("/") + "/internal/memory-llm",
                                 data=data, headers=headers)
    try:
        with _bridge_http.open(req, timeout=timeout) as response:
            if response.status != 200:
                raise PlanBridgeError(response.status, "Memory bridge refused the request.")
            return json.load(response)
    except HTTPError as exc:
        with exc:
            try:
                message = json.load(exc).get("message")
            except (AttributeError, OSError, ValueError, RecursionError):
                message = None
        if not isinstance(message, str) or not message:
            message = "Memory bridge refused the request."
        raise PlanBridgeError(exc.code, message) from None


def _plan_route() -> bool:
    try:
        return _bridge_request(timeout=3).get("route") == "chatgpt"
    except Exception:
        return False


class PlanBridgeLLM(NonThinkingLLM):
    def __init__(self):
        # Each extraction batch owns its client and its failure state.
        self._failure = None
        self._failure_lock = threading.Lock()

    @property
    def failure(self):
        with self._failure_lock:
            return self._failure

    def _record_failure(self, kind):
        with self._failure_lock:
            self._failure = kind
        log(f"ChatGPT memory bridge error ({kind})")

    def chat(self, messages, *, temperature=None, max_tokens=None) -> str:
        clock = globals().get("time")
        t0 = clock.monotonic() if clock is not None else 0.0
        job_var = globals().get("_SIDECAR_JOB")
        job_name = job_var.get() if job_var is not None else "sidecar_extract"
        err_kind = None
        try:
            text_messages = [{"role": item["role"], "content": str(item["content"])}
                             for item in messages]
            reply = _bridge_request(timeout=240, messages=text_messages)["text"]
            if not isinstance(reply, str):
                raise ValueError("invalid reply")
            return reply
        except PlanBridgeError as exc:
            err_kind = type(exc).__name__
            self._record_failure(f"HTTP {exc.status_code}" if exc.status_code else "unavailable")
            raise
        except Exception as exc:
            err_kind = type(exc).__name__
            self._record_failure("request error")
            raise PlanBridgeError(None, "Memory bridge request failed.") from None
        finally:
            log_call = globals().get("_log_sidecar_call")
            if log_call is not None:
                elapsed = (clock.monotonic() - t0) if clock is not None else 0.0
                log_call(
                    job=job_name, provider="chatgpt", in_tok=None, reused_tok=None,
                    out_tok=None, thinking=_learning_reasoning(),
                    elapsed_s=elapsed, error_kind=err_kind,
                )

    def chat_structured(self, messages, schema, *, temperature=None):
        try:
            result = super().chat_structured(messages, schema, temperature=temperature)
            if not isinstance(result, dict):
                raise ValueError("invalid reply")
            return result
        except (ValueError, RecursionError):
            self._record_failure("invalid reply")
            raise PlanBridgeError(422, "Memory bridge sent an invalid structured reply.") from None


_llm = None
_llm_sig = None


def get_llm(settings=None):
    """LLM client built from the app's LIVE settings (hot reload: any change
    of server, model or key in the app is picked up on the next learning
    batch). The key may be empty (a keyless local / LAN server is a valid
    target). A keyless probe and the client both send the same placeholder
    the app sends (llm.py, "unsloth")."""
    global _llm, _llm_sig
    sig = _read_app_llm() if settings is None else settings
    server, model, key = sig
    if _llm is None or _llm_sig != sig:
        _llm = NonThinkingLLM(LLMConfig(base_url=server, api_key=key or "unsloth",
                                        model=model, temperature=0.0, max_tokens=2048,
                                        timeout=240.0))
        _llm_sig = sig
    return _llm


def _is_auth_rejection(exc):
    status = getattr(exc, "status_code", None)
    return (getattr(exc, "code", None) if status is None else status) in (401, 403)


def _extract_with_current_llm(collect):
    settings = _learning_provider()
    try:
        return _extract_with(settings, collect)
    except Exception as exc:
        if not _says_model_missing(exc) or not _helper_is_missing(settings):
            raise
        return _extract_with(_learning_provider(), collect)


def _extract_with(settings, collect):
    server, model, key = settings
    local = _is_local_host(server)
    if not model or (not local and not key):
        raise LearningUnavailable()
    try:
        if local:
            ready, listed = llm_ready(server, model, key, raise_auth=True)
            if not ready and listed and _helper_is_missing(settings):
                return _extract_with(_learning_provider(), collect)
            if not ready:
                raise LearningUnavailable()
        return collect(get_llm(settings))
    except Exception as exc:
        if not _is_auth_rejection(exc):
            raise
        updated = _learning_provider()
        if updated[2] == key:
            raise
        return collect(get_llm(updated))


def _extract_for_learning_job(collect):
    mode, _ = _learning_mode()
    if mode in ("custom", "builtin"):
        return _extract_with_current_llm(collect)
    if mode != "chatgpt" or not _plan_route():
        raise LearningUnavailable()

    bridge = PlanBridgeLLM()
    log("learning via ChatGPT plan (through the app)")
    try:
        return collect(bridge)
    except PlanBridgeError as exc:
        log(f"ChatGPT memory extraction failed ({bridge.failure or 'unavailable'})")
        if exc.status_code in (None, 403, 429, 502):
            # Leave the batch pending without using up its failure attempts
            # while consent, mode, or plan availability is changing.
            raise LearningUnavailable() from None
        raise


def _seed_index():
    """One-time: seed the persisted lore index + the dialogue_index placeholder
    so the first startup skips the ~8.5-min lore rebuild (gotcha a). The
    placeholder is never loaded - dialogue memory is OFF; it only satisfies
    the library's load-or-rebuild gate."""
    os.makedirs(DATA_DIR, exist_ok=True)
    # Lore version (2026-12-01): the copy above happens once, so new lore
    # never reached an install that already had it. When the shipped seed's
    # lore_version.txt differs from the one this install last took, the lore
    # index (built ONLY from assets/Amadeus/Information - her learned memories
    # live elsewhere, in memory.db and the structured indexes) is replaced.
    # The mark is written once per version, so a rebuild can never loop.
    seed_ver = _read_text(os.path.join(SEED_DIR, LORE_VERSION_FILE))
    live_mark = os.path.join(DATA_DIR, LORE_VERSION_FILE)
    if seed_ver and _read_text(live_mark) != seed_ver:
        old = os.path.join(DATA_DIR, "info_index")
        if os.path.isdir(os.path.join(SEED_DIR, "info_index")) and os.path.isdir(old):
            shutil.rmtree(old)
            log(f"lore updated to {seed_ver}: replacing info_index/")
    for sub in ("info_index", "dialogue_index"):
        src, dst = os.path.join(SEED_DIR, sub), os.path.join(DATA_DIR, sub)
        if os.path.isdir(src) and not os.path.exists(os.path.join(dst, "nodes.json")):
            shutil.copytree(src, dst)
            log(f"seeded {sub}/ from {os.path.basename(SEED_DIR)}")
    if seed_ver and _read_text(live_mark) != seed_ver:
        with open(live_mark, "w", encoding="utf-8") as f:
            f.write(seed_ver + "\n")


LORE_VERSION_FILE = "lore_version.txt"


def _read_text(path) -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _total_ram_gb():
    """Installed memory in GB, or None when it cannot be read."""
    try:
        if os.name == "nt":
            import ctypes

            class _MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            ms = _MS()
            ms.dwLength = ctypes.sizeof(_MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
                return ms.ullTotalPhys / 2**30
            return None
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except (AttributeError, OSError, ValueError):
        return None


EMBED_32BIT_MIN_RAM_GB = 24


def _embedder_bits() -> int:
    """32-bit on PCs with plenty of memory: PyTorch's 16-bit maths on the
    processor is slow (measured 2026-10-20, 5800X3D: 0.56 s vs 0.17 s per
    lookup, 2.05 s vs 0.34 s per 8 notes) and lookups that passed the app's
    6 s limit cost her memories. It needs ~1.2 GB more memory, so smaller
    PCs keep 16-bit (see _build_engine). CM_EMBED_BITS=16/32 overrides."""
    forced = os.environ.get("CM_EMBED_BITS", "").strip()
    if forced in ("16", "32"):
        return int(forced)
    ram = _total_ram_gb()
    return 32 if ram is not None and ram >= EMBED_32BIT_MIN_RAM_GB else 16


def _build_engine():
    """The heavy startup, run in a background thread: the 16-bit embedder,
    the persisted lore cache and the extraction state. Until it finishes,
    the endpoints serve the no-memory baseline and /save queues turns.

    The model ships half-precision weights (its config declares bfloat16);
    pin 16-bit explicitly so a fresh install can never silently double the
    footprint by loading full-precision, and load through the low-memory
    path (weights are materialized shard by shard instead of double-copied)
    to keep the load-time memory peak as small as it can be (2026-10-07:
    the 18 GB test box, sharing RAM with a local 27 B model, failed a 55 MB
    allocation). 16-bit vs 32-bit moves retrieval rankings only at ~1e-3
    relative precision - imperceptible for cosine similarity. Encoded
    vectors are cast back to float32 before storage. Since 2026-10-20 PCs
    with >= EMBED_32BIT_MIN_RAM_GB load 32-bit instead (3-6x faster
    lookups, see _embedder_bits).
    """
    global store, memories, agent, _emb, _learning_jobs
    with _engine_lock:
        if _engine_state["ready"]:
            return
        _engine_state["status"] = "loading"
        t0 = time.time()
        try:
            import torch
            from sentence_transformers import SentenceTransformer
            bits = _embedder_bits()
            model = SentenceTransformer(
                EMBED_MODEL, device="cpu",
                model_kwargs={"torch_dtype": torch.float32 if bits == 32 else torch.float16,
                              "low_cpu_mem_usage": True})
            log(f"embedder loaded in {time.time()-t0:.1f}s (CPU {bits}-bit, "
                f"dim={model.get_embedding_dimension()})")

            from character_memory.rag.hybrid import HybridSearch
            from character_memory.agent import CharacterAgent
            from character_memory.prompts import PromptConfig
            from character_memory.memory.character_base import CharacterInfoMemory
            from character_memory.memory.user_facts import UserFactMemory
            from character_memory.memory.episodic import EpisodicMemory
            from character_memory.memory.user_summary import UserSummaryMemory
            from character_memory.memory.emotion import EmotionStatus
            from character_memory.memory.user_directives import UserDirectiveMemory
            from character_memory.memory.store import SQLiteStore

            _seed_index()
            store = SQLiteStore(os.path.join(DATA_DIR, "memory.db"))
            _emb = STEmbedder(model, bits)
            memories = [
                CharacterInfoMemory(HybridSearch(_emb)),        # lore (RAG, no extraction)
                UserFactMemory(store, HybridSearch(_emb)),
                EpisodicMemory(store, HybridSearch(_emb)),
                UserSummaryMemory(store, HybridSearch(_emb)),
                EmotionStatus(store),
                UserDirectiveMemory(store, HybridSearch(_emb)),
            ]
            agent = CharacterAgent(
                directory=ASSETS, name="Amadeus", save_directory=DATA_DIR,
                persona=_persona_with_pronouns(), store=store,
                prompt_config=PromptConfig(section_order=list(PROMPT_SECTION_ORDER)),
            )
            agent.load(llm=get_llm(), embedder=_emb, memories=memories)
            t1 = time.time()
            agent.build()
            _learning_jobs = LearningJobs(store)
            log(f"agent built in {time.time()-t1:.1f}s (a ~508s number would mean a lore REBUILD)")

            # Flush retained startup turns, then resume work saved before restart.
            with _queue_lock:
                queued = list(_pending_saves)
                _pending_saves.clear()
            if queued:
                log(f"flushing {len(queued)} turn(s) that arrived while the engine loaded")
            for item in queued:
                try:
                    _process_save(item)
                except ValueError as e:
                    log(f"dropping queued turn for chat {item.chat_id} ({e})")
            _engine_state.update(status="ready", ready=True, seconds=time.time()-t0)
            global _learning_thread
            _learning_thread = threading.Thread(target=_run_learning_worker, daemon=True, name="cm-learning")
            _learning_thread.start()
            log(f"== memory engine ready in {time.time()-t0:.0f}s ==")
        except Exception as e:
            error = type(e).__name__
            _engine_state.update(status="failed", error=error)
            log(f"WARNING: memory engine failed to load ({error}) - the service "
                "keeps serving the no-memory baseline and /save keeps "
                "queuing turns; relaunching Amadeus retries the load")


# --------------------------------------------------------------------------- #
# Extraction worker (background; one batch at a time across chats)
# --------------------------------------------------------------------------- #
_write_lock = threading.Lock()
_extract_condition = threading.Condition()
_extracting_chats: set = set()
_extract_requests: dict = {}
_urgent_chats: set = set()
_last_activity_at: float = 0.0
_learning_jobs = None


def _note_activity() -> None:
    global _last_activity_at
    with _extract_condition:
        _last_activity_at = time.monotonic()


def _quiet_wait_seconds(chat_id: str) -> float:
    """Seconds automatic learning should still wait for chat quiet / 429 cooldown.
    Explicit POST /extract requests (urgent chats) bypass the quiet delay."""
    with _extract_condition:
        if chat_id in _urgent_chats:
            return 0.0
        last_act = _last_activity_at
    now = time.monotonic()
    wait = 0.0
    if EXTRACT_QUIET_S > 0 and last_act > 0.0:
        wait = max(wait, (last_act + EXTRACT_QUIET_S) - now)
    busy_at = globals().get("_last_busy_at", 0.0)
    if EXTRACT_BUSY_COOLDOWN_S > 0 and busy_at > 0.0:
        wait = max(wait, (busy_at + EXTRACT_BUSY_COOLDOWN_S) - now)
    return max(0.0, wait)


def _start_background_extract(chat_id: str, *, urgent: bool = False) -> bool:
    with _extract_condition:
        if urgent:
            _urgent_chats.add(chat_id)
        if chat_id in _extract_requests:
            if urgent:
                _extract_condition.notify()
            return False
        _extract_requests[chat_id] = None
        _extract_condition.notify()
        return True

_learning_thread = None
_draining = threading.Event()


def _run_learning_worker():
    initialized = False
    draining = globals().get("_draining")
    while not draining or not draining.is_set():
        chat_id = None
        try:
            if not initialized:
                _learning_jobs.enqueue_catchup()
                _learning_jobs.enqueue_profile_refresh()
                for chat_id in _learning_jobs.unassigned_chats():
                    _start_background_extract(chat_id)
                initialized = True
            with _extract_condition:
                chat_id = next(iter(_extract_requests), None)
                if chat_id is not None:
                    del _extract_requests[chat_id]
            if chat_id is not None:
                _learning_jobs.enqueue_chat(chat_id)
                if _learning_jobs.unassigned_count(chat_id):
                    _start_background_extract(chat_id)
            job = _learning_jobs.next_due()
            if job is not None:
                quiet_fn = globals().get("_quiet_wait_seconds")
                quiet_wait = quiet_fn(str(job.get("chat_id") or "")) if quiet_fn is not None else 0.0
                if quiet_wait > 0.0:
                    with _extract_condition:
                        if not _extract_requests:
                            _extract_condition.wait(min(quiet_wait, 5.0))
                    continue
                with _extract_condition:
                    _extracting_chats.add(job["chat_id"])
                    urgent_set = globals().get("_urgent_chats")
                    if urgent_set is not None:
                        urgent_set.discard(job["chat_id"])
                job_var = globals().get("_SIDECAR_JOB")
                tok = None
                if job_var is not None:
                    job_tag = (
                        "sidecar_profile_refresh"
                        if str(job.get("id") or "").startswith("profile-refresh:")
                        else "sidecar_extract"
                    )
                    tok = job_var.set(job_tag)
                try:
                    _learning_jobs.run(job, agent, _extract_for_learning_job, log)
                finally:
                    if job_var is not None and tok is not None:
                        job_var.reset(tok)
                    with _extract_condition:
                        _extracting_chats.discard(job["chat_id"])
                continue

            with _extract_condition:
                if not _extract_requests and not (draining and draining.is_set()):
                    _extract_condition.wait(_learning_jobs.seconds_until_due())
        except Exception as exc:
            log(f"learning worker error={type(exc).__name__}")
            if chat_id is not None:
                _start_background_extract(chat_id)
            if draining:
                draining.wait(UNAVAILABLE_DELAY)
            else:
                time.sleep(UNAVAILABLE_DELAY)


# --------------------------------------------------------------------------- #
# Active-conversation pre-ranking filter (verbatim-window aware, thread-safe)
# --------------------------------------------------------------------------- #
# Items from OTHER tabs and global items (user_summary, user_directives,
# emotion) are always eligible. Items learned from `active_chat_id` are hidden
# BEFORE top-N ranking and recall-count bumps only while at least one of their
# source messages is still verbatim in the prompt:
#   - new mirrors carry `backend_message_id` -> exact match against visible IDs;
#   - existing legacy rows lack `backend_message_id` -> matched by message time
#     >= verbatim_since - VERBATIM_MARGIN_SECONDS.
# Legacy callers passing `exclude_chat_id` without `verbatim_since` or
# `visible_message_ids` keep the old whole-tab exclusion behaviour.
def _parse_source_ids(raw) -> list[int]:
    if not raw:
        return []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (ValueError, TypeError):
            return []
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        try:
            out.append(int(item))
        except (TypeError, ValueError):
            continue
    return out


def _make_active_tab_filter(
    store_obj,
    *,
    active_chat_id: Optional[str] = None,
    exclude_chat_id: Optional[str] = None,
    verbatim_since: Optional[float] = None,
    visible_message_ids: Optional[list[int]] = None,
    margin_seconds: float = VERBATIM_MARGIN_SECONDS,
):
    """Return a pre-ranking predicate ``keep(memory_name, row) -> bool`` or None."""
    # Legacy whole-tab exclusion (old GET /context callers or no verbatim window given).
    if exclude_chat_id and verbatim_since is None and visible_message_ids is None:
        target = str(exclude_chat_id)
        return lambda _name, row: str(row.get("chat_id") or "") != target

    target_chat = str(active_chat_id) if active_chat_id else None
    if not target_chat:
        return None
    if verbatim_since is None and visible_message_ids is None:
        return lambda _name, row: str(row.get("chat_id") or "") != target_chat

    visible_set = {int(mid) for mid in (visible_message_ids or ()) if mid is not None}
    cutoff = (
        float(verbatim_since) - float(margin_seconds)
        if verbatim_since is not None
        else None
    )
    msg_info: dict[int, tuple[Optional[int], Optional[float], Optional[float]]] = {}
    try:
        cols = set(store_obj.columns("messages"))
        has_bid = "backend_message_id" in cols
        sql = (
            "SELECT id, occurred_at, created_at, backend_message_id FROM messages WHERE chat_id = ?"
            if has_bid
            else "SELECT id, occurred_at, created_at FROM messages WHERE chat_id = ?"
        )
        for mrow in store_obj.execute(sql, [target_chat]):
            bid = mrow.get("backend_message_id") if has_bid else None
            msg_info[int(mrow["id"])] = (
                int(bid) if bid is not None else None,
                mrow.get("occurred_at"),
                mrow.get("created_at"),
            )
    except Exception:
        msg_info = {}

    def _keep(_mem_name: str, row: dict) -> bool:
        if str(row.get("chat_id") or "") != target_chat:
            return True
        source_ids = _parse_source_ids(row.get("source_message_ids"))
        matched_any = False
        for smid in source_ids:
            info = msg_info.get(smid)
            if info is None:
                continue
            matched_any = True
            backend_id, occurred_at, created_at = info
            if backend_id is not None:
                if backend_id in visible_set:
                    return False
                continue
            msg_time = occurred_at if occurred_at is not None else created_at
            if cutoff is None:
                return False
            if msg_time is None or float(msg_time) >= cutoff:
                return False
        if matched_any:
            return True
        row_time = row.get("occurred_at") if row.get("occurred_at") is not None else row.get("created_at")
        if cutoff is not None and row_time is not None:
            return float(row_time) < cutoff
        return False

    return _keep


# --------------------------------------------------------------------------- #
# HTTP surface
# --------------------------------------------------------------------------- #
app = FastAPI(title="amadeus-charactermemory-sidecar")


class SaveIn(BaseModel):
    chat_id: str
    role: str
    content: str
    user: str = USER_ID
    title: str = ""
    occurred_at: Optional[float] = None
    backend_message_id: Optional[int] = None


class ContextIn(BaseModel):
    chat_id: str
    user: str = USER_ID
    memories: Optional[str] = None
    query: Optional[str] = None
    caption_query: Optional[str] = None
    caption_weight: Optional[float] = None
    followup_query: Optional[str] = None
    followup_weight: Optional[float] = None
    active_chat_id: Optional[str] = None
    exclude_chat_id: Optional[str] = None
    verbatim_since: Optional[float] = None
    visible_message_ids: Optional[list[int]] = None


def _get_or_create_chat(chat_id: str, user: str, title: str):
    from character_memory.chat import Chat   # heavy import; engine is ready by now
    chat = agent.load_chat(chat_id)
    if chat is not None:
        return chat
    now = time.time()
    t = title or f"amadeus-{chat_id}"
    agent.store.upsert("chats", {"id": chat_id, "user_id": user, "title": t,
                                 "created_at": now}, pk="id")
    return Chat(chat_id, user, agent.store, title=t, created_at=now)


def _process_save(req) -> "tuple[int, bool]":
    """The /save work for one turn (chat row + message + learning trigger).
    Shared by the live endpoint and the queue flush after the engine loads."""
    if req.role not in ("user", "assistant"):
        raise ValueError("role must be 'user' or 'assistant'")
    if not req.content.strip():
        raise ValueError("empty content")
    note_fn = globals().get("_note_activity")
    if note_fn is not None:
        note_fn()
    with _write_lock:
        chat = _get_or_create_chat(req.chat_id, req.user, req.title)
        chat.add_message(
            req.role,
            req.content,
            occurred_at=req.occurred_at,
            backend_message_id=getattr(req, "backend_message_id", None),
        )
    un = len(chat.unextracted())
    started = False
    if (req.role == "user" and un >= EXTRACT_INTERVAL
            and _learning_jobs.unassigned_count(chat.id) >= EXTRACT_INTERVAL):
        started = _start_background_extract(chat.id)
    return un, started


@app.get("/health")
def health():
    if _engine_state["ready"]:
        un = sum(len(c.unextracted()) for c in agent.list_chats())
        chats = len(agent.list_chats())
    else:
        un = 0
        chats = 0
    with _queue_lock:
        queued = len(_pending_saves)
    mode, _ = _learning_mode()
    if mode == "chatgpt":
        server, model, ok = "chatgpt-plan (via app)", "", _plan_route()
    else:
        try:
            server, model, key = _learning_provider()
        except LearningUnavailable:
            server, model, ok = "", "", False
        else:
            ok, _loaded = llm_ready(server, model, key, timeout=3.0)
    return {"ok": True, "service": "amadeus-cm-sidecar", "character": "Amadeus",
            "port": PORT, "engine": _engine_state["status"],
            "engine_seconds": _engine_state["seconds"],
            "queued": queued, "llm": {"base": server, "model": model, "ready": ok},
            "chats": chats, "unextracted": un,
            "extracting": sorted(_extracting_chats), "pid": os.getpid()}


@app.post("/save")
def save(req: SaveIn):
    """Mirror a turn for background learning.

    During startup the queue retains the newest _SAVE_QUEUE_MAX turns.
    Once ready, the engine persists incoming turns and schedules learning.
    """
    global _queue_truncated
    if not _engine_state["ready"]:
        with _queue_lock:
            _pending_saves.append(req)
            if len(_pending_saves) > _SAVE_QUEUE_MAX:
                # Keep only the newest turns: older ones are lost either way
                # (the engine failed or is stalled), and the queue must not
                # become a second, unbounded database.
                del _pending_saves[:-_SAVE_QUEUE_MAX]
                if not _queue_truncated:
                    _queue_truncated = True
                    log(f"WARNING: save queue exceeded {_SAVE_QUEUE_MAX} turns "
                        "while the engine was unavailable - oldest drops are "
                        "now discarded (the memory engine failed to load; "
                        "relaunching Amadeus retries it)")
            queued = len(_pending_saves)
        return {"ok": True, "chat_id": req.chat_id, "queued": True,
                "unextracted": queued, "extraction_started": False}
    try:
        un, started = _process_save(req)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "chat_id": req.chat_id, "queued": False,
            "unextracted": un, "extraction_started": started}


def _blend_vectors(primary, secondary, weight: float):
    """Unit-normalized weighted combination of two equal-length vectors."""
    if primary is None:
        return secondary
    if secondary is None or weight <= 0.0:
        return primary
    if len(primary) != len(secondary):
        return primary
    raw = [float(a) + float(weight) * float(b) for a, b in zip(primary, secondary)]
    norm = math.sqrt(math.fsum(x * x for x in raw))
    if not math.isfinite(norm) or norm <= 0.0:
        return primary
    return [x / norm for x in raw]


def _run_context(
    chat_id: str,
    *,
    user: str = USER_ID,
    memories: Optional[str] = None,
    query: Optional[str] = None,
    caption_query: Optional[str] = None,
    caption_weight: Optional[float] = None,
    followup_query: Optional[str] = None,
    followup_weight: Optional[float] = None,
    active_chat_id: Optional[str] = None,
    exclude_chat_id: Optional[str] = None,
    verbatim_since: Optional[float] = None,
    visible_message_ids: Optional[list[int]] = None,
) -> dict:
    if not _engine_state["ready"]:
        return {
            "chat_id": chat_id,
            "context_text": "",
            "sections": {},
            "note": "memory engine still loading - baseline until it is ready",
            "meta": {"status": "loading"},
        }
    note_fn = globals().get("_note_activity")
    if note_fn is not None:
        note_fn()
    from character_memory.memory.structured import recall_row_filter

    t0 = time.time()
    requested_types = (
        [m.strip() for m in memories.split(",") if m.strip()]
        if memories
        else None
    )
    query_text = (query or "").strip()
    embed_text = query_text[:EMBED_MAX_CHARS] if query_text else ""
    default_cap_w = globals().get("CAPTION_QUERY_WEIGHT_DEFAULT", 0.6)
    try:
        cap_w = float(default_cap_w if caption_weight is None else caption_weight)
    except (TypeError, ValueError):
        cap_w = float(default_cap_w)
    cap_w = max(0.0, min(1.0, cap_w))
    raw_cap = (caption_query or "").strip()
    caption_embed_text = raw_cap[:EMBED_MAX_CHARS] if (raw_cap and cap_w > 0.0) else ""
    try:
        fu_w = float(0.65 if followup_weight is None else followup_weight)
    except (TypeError, ValueError):
        fu_w = 0.65
    fu_w = max(0.0, min(1.0, fu_w))
    raw_fu = (followup_query or "").strip()
    followup_embed_text = raw_fu[:EMBED_MAX_CHARS] if (raw_fu and fu_w > 0.0) else ""
    chat = agent.load_chat(chat_id)

    if embed_text or caption_embed_text:
        prior = chat.messages() if chat is not None else []
        target = prior + [{"role": "user", "content": embed_text, "occurred_at": time.time()}]
        effective_types = requested_types
    else:
        n_user = 0
        if chat is not None:
            n_user = agent.store.execute(
                "SELECT COUNT(*) AS n FROM messages WHERE chat_id = ? AND role = 'user'",
                [chat_id],
            )[0]["n"]
        if chat is not None and n_user > 0:
            target = chat
            effective_types = requested_types
        else:
            # Brand-new tab (before its first mirrored turn): still serve the
            # learned user profile if one exists and was requested.
            summary_mem = agent.memories.get("user_summary")
            want_summary = requested_types is None or "user_summary" in requested_types
            if want_summary and summary_mem is not None and summary_mem.get_summary(user) is not None:
                target = ""
                effective_types = ["user_summary"]
            else:
                return {
                    "chat_id": chat_id,
                    "context_text": "",
                    "sections": {},
                    "meta": {
                        "status": "empty",
                        "sections": {},
                        "chars": 0,
                        "elapsed_ms": int((time.time() - t0) * 1000),
                        "embed_ms": 0,
                    },
                }

    opts: dict = {}
    if effective_types is not None:
        opts["memory_types"] = effective_types
    extra_q = []
    if caption_embed_text:
        extra_q.append((caption_embed_text, cap_w))
    if followup_embed_text:
        extra_q.append((followup_embed_text, fu_w))
    if extra_q:
        opts["extra_queries"] = extra_q
    row_filter = _make_active_tab_filter(
        agent.store,
        active_chat_id=active_chat_id,
        exclude_chat_id=exclude_chat_id,
        verbatim_since=verbatim_since,
        visible_message_ids=visible_message_ids,
        margin_seconds=VERBATIM_MARGIN_SECONDS,
    )
    learning = bool(_extracting_chats)
    _embed_clock.seconds = 0.0
    query_vector = None
    typed_query_vector = None
    embedding_fingerprint = None
    with _embed_admission.foreground():
        if not _embed_admission.wait_for_background(REPLY_BACKGROUND_WAIT_SECONDS):
            return {
                "chat_id": chat_id,
                "context_text": "",
                "sections": {},
                "note": "embedder busy",
                "meta": {"status": "busy", "elapsed_ms": int((time.time() - t0) * 1000)},
            }
        to_embed = [t for t in (embed_text, caption_embed_text, followup_embed_text) if t]
        if to_embed and _emb is not None:
            try:
                vecs = _emb.embed(to_embed)
                by_text = dict(zip(to_embed, vecs))
                v_typed = by_text.get(embed_text) if embed_text else None
                v_cap = by_text.get(caption_embed_text) if caption_embed_text else None
                blend_fn = globals().get("_blend_vectors")
                if v_typed is not None and v_cap is not None and blend_fn is not None:
                    blended = blend_fn(v_typed, v_cap, cap_w)
                else:
                    blended = v_typed if v_typed is not None else v_cap
                if blended is not None:
                    query_vector = [round(float(x), 5) for x in blended]
                    embedding_fingerprint = _emb.wire_fingerprint
                if v_typed is not None and caption_embed_text:
                    typed_query_vector = [round(float(x), 5) for x in v_typed]
            except Exception as exc:
                log(f"context query embed failed: {type(exc).__name__}")
        with recall_row_filter(row_filter):
            snap = agent.build_context_snapshot(target, user_id=user, **opts)
    text = "\n\n".join(snap.sections.values())
    meta_sections = {}
    for sec_name, rec in snap.recalls.items():
        entries = []
        for it in rec.items:
            rid = it.metadata.get("id")
            entries.append({
                "id": int(rid) if rid is not None else None,
                "score": round(float(it.score), 3),
                "chat_id": (
                    str(it.metadata.get("chat_id"))
                    if it.metadata.get("chat_id") is not None
                    else None
                ),
            })
        meta_sections[sec_name] = entries
    elapsed_ms = int((time.time() - t0) * 1000)
    embed_ms = int(_embed_clock.seconds * 1000)
    meta = {
        "status": "ok" if text else "empty",
        "sections": meta_sections,
        "chars": len(text),
        "elapsed_ms": elapsed_ms,
        "embed_ms": embed_ms,
    }
    log(f"context chat={chat_id}: {len(text)} chars, {len(snap.sections)} "
        f"sections, {time.time()-t0:.2f}s (embedder {_embed_clock.seconds:.2f}s"
        f"{', while learning' if learning else ''})")
    out = {
        "chat_id": chat_id,
        "context_text": text,
        "sections": snap.sections,
        "context_order": list(snap.sections),
        "meta": meta,
    }
    if query_vector is not None:
        out["embedding_fingerprint"] = embedding_fingerprint
        out["query_vector"] = query_vector
        out["query_embedded_text"] = embed_text
        if caption_embed_text:
            out["caption_embedded_text"] = caption_embed_text
            out["caption_weight"] = cap_w
        if typed_query_vector is not None:
            out["typed_query_vector"] = typed_query_vector
    return out


@app.get("/context")
def context(chat_id: str, user: str = USER_ID,
            memories: Optional[str] = None,
            exclude_chat_id: Optional[str] = None):
    """Legacy GET endpoint kept for backward compatibility with older callers."""
    return _run_context(
        chat_id,
        user=user,
        memories=memories,
        exclude_chat_id=exclude_chat_id,
    )


@app.post("/context")
def context_post(req: ContextIn):
    """JSON /context endpoint: searches with the current user message, applies
    the verbatim-window pre-ranking filter, and returns the query vector."""
    return _run_context(
        req.chat_id,
        user=req.user,
        memories=req.memories,
        query=req.query,
        caption_query=req.caption_query,
        caption_weight=req.caption_weight,
        followup_query=req.followup_query,
        followup_weight=req.followup_weight,
        active_chat_id=req.active_chat_id,
        exclude_chat_id=req.exclude_chat_id,
        verbatim_since=req.verbatim_since,
        visible_message_ids=req.visible_message_ids,
    )


@app.post("/extract")
def extract_now(chat_id: Optional[str] = None, min_new: int = 0):
    """Learn now. min_new (cross-tab learn-on-leave, 2026-11-12): skip a chat
    with fewer than that many messages not learned from yet."""
    if not _engine_state["ready"]:
        return {"ok": False, "targets": [chat_id] if chat_id else [],
                "started": 0, "note": "memory engine still loading"}
    targets = [chat_id] if chat_id else [c.id for c in agent.list_chats()]
    started = 0
    for t in targets:
        chat = agent.load_chat(t)
        if chat is not None and _learning_jobs.unassigned_count(t) >= max(1, int(min_new)):
            started += 1 if _start_background_extract(t, urgent=True) else 0
    return {"ok": True, "targets": targets, "started": started}


class EmbedIn(BaseModel):
    texts: list
    recall_turn: int | None = None
    wait_seconds: float = EMBED_ADMISSION_MAX_SECONDS
    background: bool = False


class EmbedJobIn(BaseModel):
    job_id: str
    texts: list[str]


def _encode_wire(texts):
    vecs = _emb.encode(texts)
    return {"embedding_fingerprint": _emb.wire_fingerprint,
            "vectors": [[round(float(x), 5) for x in v] for v in vecs]}


@app.post("/embed/transcript")
async def submit_transcript_embed(req: EmbedJobIn):
    if not _engine_state["ready"] or _emb is None:
        return {"status": "unavailable"}
    if not req.job_id or not 0 < len(req.texts) <= TRANSCRIPT_EMBED_MAX_TEXTS:
        return {"status": "failed"}
    return _transcript_embed_jobs.submit(req.job_id, _encode_wire,
                                         [text[:EMBED_MAX_CHARS] for text in req.texts])


@app.get("/embed/transcript/{job_id}")
async def poll_transcript_embed(job_id: str):
    return _transcript_embed_jobs.poll(job_id)


@app.post("/embed")
def embed_endpoint(req: EmbedIn):
    """Meaning vectors for short texts (2026-11-13, the app's "compare
    meaning" checks: weather questions, file recall, the made-up weather
    net). Reuses the memory engine's own embedder - never a second copy.
    Normalized, so a dot product is the cosine similarity. While the engine
    is still loading: ok False (the app then uses its word rules)."""
    if not _engine_state["ready"] or _emb is None:
        return {"ok": False, "note": "memory engine still loading"}
    texts = [str(t or "")[:EMBED_MAX_CHARS] for t in (req.texts or [])][:EMBED_MAX_TEXTS]
    if not texts:
        return {"ok": True, "vectors": []}
    trace = getattr(req, "recall_turn", None)
    started = time.monotonic()
    queued = processing = 0.0
    status = "error"
    try:
        cached = _emb.get_cached(texts)
        if cached is not None:
            status = "hit"
            return {
                "ok": True,
                "embedding_fingerprint": _emb.wire_fingerprint,
                "vectors": [[round(float(x), 5) for x in v] for v in cached],
            }
        if req.background:
            # A tiny background request (the app's mention judge) may wait
            # for the gap between transcript batches; larger ones never wait.
            small = (len(texts) <= EMBED_BACKGROUND_SMALL_TEXTS
                     and all(len(t) <= EMBED_BACKGROUND_SMALL_CHARS for t in texts))
            wait = min(EMBED_BACKGROUND_WAIT_SECONDS, max(0.0, req.wait_seconds)) if small else 0.0
            admitted = (_embed_admission.wait_background(wait) if wait > 0
                        else _embed_admission.try_background())
            if not admitted:
                return {"ok": False, "note": "embedder busy"}
            try:
                return {"ok": True, **_encode_wire(texts)}
            finally:
                _embed_admission.release()
        wait = min(EMBED_ADMISSION_MAX_SECONDS, max(0.0, req.wait_seconds))
        waiting = time.monotonic()
        with _embed_admission.encode(wait) as admitted:
            queued = time.monotonic() - waiting
            if not admitted:
                status = "busy"
                return {"ok": False, "note": "embedder busy"}
            encoding = time.monotonic()
            try:
                result = _encode_wire(texts)
                status = "ok"
                return {"ok": True, **result}
            finally:
                processing = time.monotonic() - encoding
    except Exception as e:
        if trace is None:
            log(f"embed failed: {e!r}")
        return {"ok": False, "note": "embed failed"}
    finally:
        if trace is not None:
            log(f"recall embed turn={int(trace)} chars={sum(map(len, texts))} status={status} "
                f"queue_ms={round(queued*1000)} process_ms={round(processing*1000)} "
                f"total_ms={round((time.monotonic()-started)*1000)}")


@app.get("/memories")
def memories_endpoint():
    if not _engine_state["ready"]:
        return {"note": "memory engine still loading"}
    out = {}
    for name, m in agent.memories.items():
        if hasattr(m, "table"):
            try:
                rows = agent.store.select(m.table, limit=200)
                out[name] = {"count": len(rows), "rows": rows[:50]}
            except Exception as e:
                out[name] = {"error": repr(e)}
        else:
            out[name] = {"note": "no table (RAG or state memory)"}
    return out


def watch_unload(server, stop_dir):
    # No network shutdown endpoint. Only honor a request for this child.
    signal = os.path.join(stop_dir, f"memory.stop.{os.getpid()}")
    while not os.path.isfile(signal):
        time.sleep(0.4)
    # Drain queued saves before closing admission. Uvicorn waits for
    # active HTTP handlers, then the worker finishes its current job.
    while not _engine_state["ready"]:
        if _engine_state["status"] == "failed":
            with _queue_lock:
                if not _pending_saves:
                    break
            return
        time.sleep(0.4)
    server.should_exit = True


if __name__ == "__main__":
    import uvicorn
    log(f"== sidecar service up in {time.time()-t_start:.0f}s; serving on "
        f"http://{HOST}:{PORT} (the memory engine loads in the background "
        f"after ~{int(_ENGINE_DELAY)} s; turns mirror into a queue until "
        f"then - nothing is lost) ==")
    # Stagger the heavy load past the voice engine's own load window (see
    # the LAZY ENGINE note in the docstring). The thread is a daemon: the
    # engine is optional, and its load must never hold up a clean shutdown.
    _engine_thread = threading.Thread(target=_build_engine, daemon=True,
                                      name="cm-engine-load")
    if _ENGINE_DELAY > 0:
        _timer = threading.Timer(_ENGINE_DELAY, _engine_thread.start)
        _timer.daemon = True          # never hold up a clean shutdown
        _timer.start()
    else:
        _engine_thread.start()
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORT, log_level="warning"))
    stop_dir = os.getenv("AMADEUS_MEMORY_CONTROL")
    if stop_dir:
        threading.Thread(target=watch_unload, args=(server, stop_dir), daemon=True,
                         name="cm-unload").start()
    server.run()
    if stop_dir and _learning_thread:
        _draining.set()
        with _extract_condition:
            _extract_condition.notify_all()
        _learning_thread.join()
