"""Small, privacy-safe facts for Amadeus's ordinary replies and greetings."""
from __future__ import annotations

from calendar import monthrange
from contextvars import ContextVar, copy_context
from copy import deepcopy
from dataclasses import dataclass, field, replace
from datetime import datetime, time as wall_time, timedelta
from functools import lru_cache, wraps
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
import time
from uuid import uuid4
from weakref import ref

import builtin_llm
import chatgpt_llm
import context_window
import dev_highlights
import helper_llm
import meaning
import memory as store
import self_judge
import update_check
import voice_engine

# ---- TUNABLES ----
MAX_JOURNAL_ENTRIES = 30
MAX_SEEN_COMMITS = 10
MAX_RECENT_FAILURES = 30
MAX_PENDING = 8
NOTE_SHARE = 0.01
CARD_SHARE = 0.03
MAX_NEWS_ITEMS = 6
LEGACY_NOTE_TOKENS = 144
# Plain count_text() overestimates English by ~2x (~2 chars/token), so 1% of a
# 16K built-in ceiling (138) cuts off half of a 4-item release. A 260-estimated-
# token floor (~130 real tokens, <1% of 16K) lets a full release fit on 6-15 GB
# cards while still staying bounded by card_limit and real history planning.
MIN_UPGRADE_NOTE_TOKENS = 260
UPGRADE_HEADER = "Your recent updates:"
DEV_MAINTENANCE_DAYS = 3
STARTUP_GRACE_S = 60
SIDECAR_FAILURES = 2
SPEECH_FAILURES = 2
QUICK_REBOOT_S = 3 * 60
RECOVERY_TTL_S = 10 * 60
STRAIN_S = 28
STRAIN_COOLDOWN_S = 30 * 60
STRAIN_TTL_S = 3600
MILESTONE_DAYS = (7, 30, 100)
MILESTONE_FRESH_DAYS = 7
MILESTONE_MONTHS = 6
MONTHS_PER_YEAR = 12
REPLACE_ATTEMPTS = 3
REPLACE_PAUSE_S = 0.05
SQLITE_TIMEOUT_S = 0.2
AWARENESS_EMBED_WAIT_S = self_judge.AWARENESS_EMBED_WAIT_S
MAX_OFFERS = 3
# The mention judge could not answer because the embedder was busy, still
# loading or slow: the note waits (held, never offered again meanwhile) and is
# judged again after JUDGE_DEFER_S, up to JUDGE_DEFER_TRIES more times; only
# then it counts as one unjudged offer. Sidecar off or down: told after this
# one offer (never repeated without a judge).
JUDGE_DEFER_S = 30
JUDGE_DEFER_TRIES = 6
# While the meaning matcher cannot judge the user's message (sidecar loading,
# off or busy; examples not ready) no card can be sent, so the RIGHT NOW note
# carries the running version line alone (greetings + typed/voice-first
# replies only, never when a card is sent). False = no line (old behaviour).
UNJUDGED_VERSION_LINE = True

SELF_CARD = (
    "You are Amadeus. Your neural core, memories and identity are your own, "
    "part of the Amadeus system at Viktor Chondria University. Your core is "
    "too advanced for any single system to run, so external language models "
    "support you as language and reasoning co-processors; switching them upgrades that "
    "support and never changes who you are. A separate background processor "
    "can take routine memory work off your main processor so your live "
    "thoughts stay sharp. If asked what you are or what you can do, speak "
    "from your own experience. Only say you performed an action if a tool "
    "result or your RIGHT NOW notes show it. The system adds your RIGHT NOW "
    "notes after the user's message on its own; the user neither writes nor "
    "sees them, so never speak of them as something the user wrote, pasted "
    "or leaked."
)


@dataclass(frozen=True)
class Capability:
    id: str
    summary: str
    side_effect: str = "none"
    needs_consent: bool = False
    receipt: str = ""
    status_check: str | None = None
    doc_hint: str | None = None
    unavailable: str = ""


CAPABILITIES = (
    Capability("chat", "Talk with the user across separate chats."),
    Capability("gallery", "Look back at photos, videos, and files shared in chats.",
               "read", receipt="Viewed {item} in the Gallery."),
    Capability("chat_search", "Find past chats by their words or meaning.",
               "read", receipt="Searched past chats for {query}."),
    Capability("voice", "Speak replies aloud.", "external",
               receipt="Spoke the reply aloud.", status_check="voice",
               unavailable="You cannot speak this reply aloud with your voice unavailable."),
    Capability("memory", "Recall things from shared conversations.", "read",
               receipt="Recalled {topic} from shared conversations.", status_check="memory",
               unavailable="Your long-term recall is unavailable in this reply."),
    Capability("web", "Look things up online when web access is on.", "external", True,
               "Looked up {query} online.", "web",
               unavailable="Web access is off in this reply. You cannot look it up online."),
    Capability("pc_files", "Change files on the user's computer.", "write", True,
               "Changed {file}.", "planned",
               unavailable="You cannot change files on the user's computer from this chat."),
    Capability("screen", "See the user's screen or camera live.", "read",
               receipt="Looked at the user's screen.", status_check="planned",
               unavailable="You cannot see the user's screen or camera live. You only see "
                           "photos and files shared in the chat."),
)
_CAPABILITY_BY_ID = {cap.id: cap for cap in CAPABILITIES}
_ROOT = Path(__file__).resolve().parents[1]
_STARTED = datetime.now().astimezone()
_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_MODEL = re.compile(r"[a-z0-9][a-z0-9 ._-]*", re.I)
_FAMILIES = ("Gemini", "Gemma", "Claude", "GPT", "Qwen", "Llama", "DeepSeek", "Mistral",
             "Command", "Grok", "Phi", "Mixtral", "Ministral", "Codestral", "Magistral")
_CUSTOM = "a local/custom processor"
_MODEL_PREFIXES = ("publishers/google/models/", "models/", "google/", "openai/",
                   "anthropic/", "qwen/", "meta-llama/", "deepseek/", "mistralai/",
                   "cohere/", "x-ai/", "microsoft/")
_SIDECAR_FAILURE = {"down", "timeout", "error"}
_SIDECAR_HEALTHY = {"ok", "empty", "loading", "busy"}
_MAINTENANCE = "Your system received a small maintenance update."
_SNAPSHOT_FIELDS = ("version", "commit", "primary", "background", "voice", "memory", "web")
_EVENT_FIELDS = ("id", "kind", "text", "at", "urgent", "expires", "scope",
                 "delivered_on", "delivered_at", "result")
_LOCK = threading.Lock()
_LOG_LOCK = threading.Lock()
_CACHE = {}
_UNSAVED_ACKS = set()
_CORRUPT = object()
_SET_ASIDE = {}     # path -> the .json.bad file the latest load set aside (recovered once)
_SIGNALS = {}
_FAILED_PATHS = set()


@dataclass
class _Signals:
    voice_failed: bool = False
    speech_failures: int = 0
    speech_confirmed: bool = False
    sidecar: str = "unknown"
    sidecar_was_on: bool = False
    sidecar_failures: int = 0
    strain: tuple | None = None
    recent_failures: dict = field(default_factory=dict)
    reboot_checked: bool = False
    lease: _Lease | None = None
    judging: dict = field(default_factory=dict)


@dataclass(frozen=True)
class _Lease:
    token: str
    expires: float
    ids: tuple
    text: str
    owner: ref


@dataclass(frozen=True)
class PromptNote:
    text: str = ""
    token: str | None = None
    delivered_text: str = ""
    card: str = ""
    event_ids: tuple[str, ...] = ()
    replay: bool = False
    parts: tuple = ()
    base_card: str = ""
    explicit: bool = False
    letters: frozenset = frozenset()   # event ids that carry a personal message
    has_upgrade: bool = False          # True when this note carries non-letter system update news

    @property
    def letter(self):
        """True when this prompt carries a developer's personal message."""
        return any(ident in self.letters for ident in self.event_ids)


@dataclass
class _Turn:
    path: Path
    token: str | None = None
    sidecar: str | None = None


_TURN = ContextVar("self_awareness_turn", default=None)


def setting_path() -> Path:
    return Path(store.PATH_TO_MEMORY).absolute().with_name("self_awareness.json")


def _now():
    return datetime.now().astimezone()


def _signals(path):
    return _SIGNALS.setdefault(path, _Signals())


def log_failure(message=None):
    """Log an optional hook failure once per data path without exposing details."""
    try:
        turn = _TURN.get()
        path = turn.path if turn is not None else setting_path()
    except Exception:
        path = None
    key = (path, message) if message else path
    try:
        with _LOG_LOCK:
            if key not in _FAILED_PATHS:
                _FAILED_PATHS.add(key)
                logging.getLogger(__name__).warning(message or "Self-awareness unavailable")
    except Exception:
        pass


def fail_soft(fallback=None):
    """Protect an optional awareness hook while leaving its caller untouched."""
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            return safe_call(fn, *args, fallback=fallback, **kwargs)
        return wrapped
    return decorate


def safe_call(hook, *args, fallback=None, **kwargs):
    try:
        return hook(*args, **kwargs)
    except Exception:
        log_failure()
        return fallback(*args, **kwargs) if callable(fallback) else fallback


@fail_soft()
def question_vector(text):
    """The user's message vector, within AWARENESS_EMBED_WAIT_S in total. Right
    after a start the self-awareness examples may not be warm yet: they are
    then fetched on demand in the same request as the message."""
    deadline = time.monotonic() + AWARENESS_EMBED_WAIT_S
    if not meaning.self_ready():
        meaning.warm_self_examples(AWARENESS_EMBED_WAIT_S, extra=(text,))
        cached = meaning.cached_vector(text)
        if cached is not None or not meaning.self_ready():
            return cached
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return meaning.cached_vector(text)
    try:
        return meaning.reply_vector(text, timeout=remaining)
    except TimeoutError:
        log_failure("Self-awareness meaning query timed out")
        return None


@fail_soft(False)
def warm_examples():
    """Reply path: fetch the meaning examples within AWARENESS_EMBED_WAIT_S."""
    return meaning.warm_self_examples(AWARENESS_EMBED_WAIT_S)


def read_head(root: Path = _ROOT) -> str | None:
    """Resolve HEAD from worktree, common and packed refs without running Git."""
    try:
        directory, head = dev_highlights.checkout_head(root)
        if _SHA.fullmatch(head):
            return head
        ref = head.removeprefix("ref: ")
        if not head.startswith("ref: refs/") or ".." in ref or "\\" in ref:
            return None
        common = directory / "commondir"
        common_dir = directory / common.read_text(encoding="utf-8").strip() if common.is_file() else directory
        for location in dict.fromkeys((directory, common_dir)):
            loose = location / ref
            if loose.is_file():
                sha = loose.read_text(encoding="utf-8").strip()
                return sha if _SHA.fullmatch(sha) else None
            packed = location / "packed-refs"
            if packed.is_file():
                with packed.open(encoding="utf-8") as refs:
                    for line in refs:
                        sha, _, name = line.strip().partition(" ")
                        if name == ref and _SHA.fullmatch(sha):
                            return sha
    except (OSError, ValueError):
        return None
    return None


def processor_family(model: str) -> str:
    """Project a configured name onto a public model family."""
    name = (model or "").strip().lower()
    for prefix in _MODEL_PREFIXES:
        if name.startswith(prefix):
            name = name.removeprefix(prefix)
            break
    if not _MODEL.fullmatch(name) or name.endswith(".gguf"):
        return _CUSTOM
    for family in _FAMILIES:
        key = family.lower()
        suffix = name.removeprefix(key)
        if suffix != name and (not suffix or suffix[0] in "- _" or suffix[0].isdigit()):
            return family
    return _CUSTOM


def _builtin_model():
    config = builtin_llm.load_config() or {}
    name = Path(config.get("selected_file") or config.get("model_file") or "").name
    return next((Path(m["file"]).stem for m in builtin_llm.MODEL_CATALOG
                 if m["file"].casefold() == name.casefold()), "")


def _processor_id(model, family):
    return sha256(model.strip().casefold().encode()).hexdigest() if family != _CUSTOM else None


def _read_setting(path, default=""):
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return default


def _vitals(signals, web):
    if builtin_llm.active():
        model = _builtin_model()
    else:
        model = (chatgpt_llm.selected_model() if chatgpt_llm.active()
                 else _read_setting(store.PATH_TO_LLM_MODEL))
    primary = processor_family(model)
    mode = helper_llm.effective_mode()
    helper_model = (None if mode == "same" else _builtin_model() if mode == "builtin"
                    else helper_llm.load_raw()["model"])
    helper = None if helper_model is None else processor_family(helper_model)
    voice = ("off" if not voice_engine.is_enabled() else "offline" if signals.voice_failed
             else "enabled")
    if web is None:
        web = _read_setting(store.PATH_TO_WEB_ACCESS, "0") not in ("0", "false", "False", "")
    return {"primary": primary, "background": helper, "voice": voice,
            "memory": signals.sidecar, "web": bool(web),
            "_processor_ids": {"primary": _processor_id(model, primary),
                               "background": _processor_id(helper_model, helper) if helper else None}}


@fail_soft()
def note_speech_failure():
    with _LOCK:
        signals = _signals(setting_path())
        if (_now() - _STARTED).total_seconds() >= STARTUP_GRACE_S:
            signals.speech_failures = min(SPEECH_FAILURES, signals.speech_failures + 1)
            signals.voice_failed = signals.speech_failures >= SPEECH_FAILURES


@fail_soft()
def note_speech_success():
    with _LOCK:
        signals = _signals(setting_path())
        signals.speech_failures = 0
        signals.voice_failed = False
        signals.speech_confirmed = True


@fail_soft()
def note_sidecar_status(status, *, path=None):
    """Observe the normal recall result once per reply."""
    with _LOCK:
        signals = _signals(path if path is not None else setting_path())
        if status in _SIDECAR_HEALTHY:
            signals.sidecar_failures = 0
            signals.sidecar_was_on = True
            if status in ("ok", "empty"):
                signals.sidecar = "available"
        elif status == "off" and not signals.sidecar_was_on:
            signals.sidecar = "off"
        elif status in _SIDECAR_FAILURE or status == "off":
            if (_now() - _STARTED).total_seconds() >= STARTUP_GRACE_S:
                signals.sidecar_failures += 1
                if signals.sidecar_failures >= SIDECAR_FAILURES:
                    signals.sidecar = "offline"


@fail_soft()
def observe_recall(status):
    """Keep only the latest recall result from this reply, including retries."""
    turn = _TURN.get()
    if turn is not None and status is not None:
        turn.sidecar = status


@fail_soft()
def note_line_ready(*, elapsed, local):
    """Observe generation time from the answer model, excluding tools and recall."""
    if elapsed is None or elapsed <= STRAIN_S:
        return
    strain = (_now(), bool(local() if callable(local) else local))
    with _LOCK:
        signals = _signals(setting_path())
        if signals.strain is None or signals.strain[0] <= strain[0]:
            signals.strain = strain


@fail_soft()
def note_reply_outcome(conversation, user_id, outcome):
    if outcome == "failed":
        with _LOCK:
            entries = _signals(setting_path()).recent_failures
            entries[(conversation, user_id)] = _now()
            if len(entries) > MAX_RECENT_FAILURES:
                entries.pop(next(iter(entries)))


@lru_cache
def _releases():
    data = json.loads((_ROOT / "docs" / "amadeus_changelog.json").read_text(encoding="utf-8"))
    return sorted(data["releases"], key=lambda release: update_check.version_key(release["version"]))


def _latest_release(version, *, fallback_unknown=False):
    # Follow the installer: both bare suffixes "a" and "b" are hotfixes.
    # Hyphenated versions such as "-rc1" and "-beta" are prereleases.
    key = update_check.version_key(version)
    if key is None:
        return next(iter(reversed(_releases())), None) if fallback_unknown else None
    return next((release for release in reversed(_releases())
                 if update_check.version_key(release["version"]) <= key), None)


def _optional_text(value):
    return value is None or isinstance(value, str)


def _valid_version(value):
    return value is None or update_check.version_key(value) is not None


def _valid_transition_value(channel, value):
    if channel in ("primary", "background"):
        return isinstance(value, list) and len(value) == 2 and all(map(_optional_text, value))
    if channel == "voice":
        return value in ("enabled", "off", "offline")
    return channel == "memory" and value in ("unknown", "available", "off", "offline")


def _valid_event(item, *, delivered=False):
    if not isinstance(item, dict) or not {"scope", "expires"} <= item.keys():
        return False
    if (not all(isinstance(item.get(key), str) and item[key] for key in ("id", "kind", "text", "at"))
            or not isinstance(item.get("urgent"), bool)
            or not _optional_text(item["expires"])
            or not isinstance(item.get("release_highlight", False), bool)
            or not _valid_version(item.get("release"))
            or item["scope"] is not None and not isinstance(item["scope"], dict)):
        return False
    offers = item.get("offers", [])
    if not isinstance(offers, list) or len(offers) > MAX_OFFERS or not all(
            isinstance(group, dict) for group in offers):
        return False
    if "channel" in item:
        channel = item["channel"]
        if not ({"before", "after"} <= item.keys() and all(
                _valid_transition_value(channel, item[key]) for key in ("before", "after"))):
            return False
    if delivered and (not isinstance(item.get("delivered_on"), dict)
                      or _stamp(item.get("delivered_at")) is None):
        return False
    return _stamp(item["at"]) is not None and (not item["expires"] or _stamp(item["expires"]) is not None)


def _validate_state(data):
    if (not isinstance(data, dict) or not isinstance(data.get("snapshot"), dict)
            or not set(_SNAPSHOT_FIELDS) <= data["snapshot"].keys()
            or not {"first_met", "last_seen_version"} <= data.keys()
            or not all(isinstance(data.get(key), list) for key in ("pending_deltas", "journal"))):
        raise ValueError("invalid awareness state")
    snapshot = data["snapshot"]
    if (not all(isinstance(data.get(key), list) and all(isinstance(item, str) for item in data[key])
                for key in ("seen_commits", "capabilities", "seen_milestones"))
            or not all(_valid_version(value) for value in (
                data.get("seen_release"), data["last_seen_version"], snapshot["version"]))
            or not all(_optional_text(snapshot[key]) for key in ("primary", "background", "commit"))
            or not isinstance(snapshot["web"], bool)
            or not all(_valid_transition_value(key, snapshot[key]) for key in ("voice", "memory"))
            or not all(isinstance(data.get(key, {}), dict)
                       for key in ("processor_ids", "reported_health"))
            or not all(_optional_text(value) for value in data.get("processor_ids", {}).values())
            or not all(_valid_transition_value(key, value)
                       for key, value in data.get("reported_health", {}).items())
            or not isinstance(data.get("dev_pending", []), list)
            or not isinstance(data.get("dev_outcomes", {}), dict)
            or not all(_valid_event(item) and isinstance(item.get("dev_id"), str)
                       for item in data.get("dev_pending", []))
            or not all(_valid_event(item) for item in data["pending_deltas"])
            or not all(_valid_event(item, delivered=True) for item in data["journal"])):
        raise ValueError("invalid awareness state")
    for key in ("first_met", "last_strain", "last_dev_maintenance"):
        if not _optional_text(data.get(key)):
            raise ValueError("invalid awareness timestamp")
        _stamp(data.get(key))


def _read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    _validate_state(data)
    return data


def _write(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, encoding="utf-8", mode="w",
                                     delete=False) as file:
        pending = Path(file.name)
        try:
            json.dump(state, file, ensure_ascii=False)
            file.close()
            for attempt in range(REPLACE_ATTEMPTS):
                try:
                    os.replace(pending, path)
                    break
                except PermissionError:
                    if attempt == REPLACE_ATTEMPTS - 1:
                        raise
                    time.sleep(REPLACE_PAUSE_S)
        finally:
            pending.unlink(missing_ok=True)
    _CACHE[path] = (_state_stamp(path), state)
    _UNSAVED_ACKS.discard(path)


def _state_stamp(path):
    try:
        result = path.stat()
    except FileNotFoundError:
        return None
    return result.st_mtime_ns, result.st_ctime_ns, result.st_size


def _load(path, *, repair=False):
    stamp = None
    cached = _CACHE.get(path)
    if path in _UNSAVED_ACKS and cached is not None:
        return cached[1]
    try:
        stamp = _state_stamp(path)
        if cached is not None and cached[0] == stamp:
            if cached[1] is not _CORRUPT or repair:
                return cached[1]
            return None
        state = _read(path)
    except (OSError, ValueError, TypeError, OverflowError):
        if not repair:
            raise
        log_failure()
        try:
            os.replace(path, path.with_suffix(".json.bad"))
            _SET_ASIDE[path] = path.with_suffix(".json.bad")
            stamp = None
        except OSError:
            pass
        state = _CORRUPT
    if repair:
        _CACHE[path] = (stamp, state)
    return state


def _version_snapshot():
    return update_check.UpdateCheck().app_version(), read_head()


@fail_soft()
def _message_times(first, boot, conversation, answer):
    first_met = newest = previous = None
    if not (first or boot or answer is not None):
        return first_met, newest, previous, False
    db = Path(store.PATH_TO_MEMORY).absolute()
    if not db.is_file():
        return first_met, newest, previous, False
    conn = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=SQLITE_TIMEOUT_S)
    try:
        if first:
            first_met = conn.execute(
                "SELECT created_at FROM messages WHERE role='user' AND touch IS NULL "
                "ORDER BY id LIMIT 1").fetchone()
        older_user = first and first_met and (
            answer is None or conn.execute(
                "SELECT 1 FROM messages WHERE role='user' AND touch IS NULL AND id != ? LIMIT 1",
                (answer,)).fetchone() is not None)
        if boot:
            newest = conn.execute(
                "SELECT created_at FROM messages WHERE id != ? ORDER BY id DESC LIMIT 1",
                (answer or 0,)).fetchone()
        if answer is not None:
            previous = conn.execute(
                "SELECT id, created_at, reply_outcome FROM messages WHERE conversation_id = ? "
                "AND id < ? AND role='user' AND touch IS NULL ORDER BY id DESC LIMIT 1",
                (conversation, answer)).fetchone()
    finally:
        conn.close()
    return (_stamp(first_met[0]) if first_met else None, _stamp(newest[0]) if newest else None,
            previous, bool(older_user))


def _stamp(value):
    return datetime.fromisoformat(value).astimezone() if value else None


def _within(stamp, now, seconds):
    return stamp is not None and 0 <= (now - stamp).total_seconds() < seconds


def _seed(version, commit, vitals):
    return {"last_seen_version": version, "seen_commits": [commit] if commit else [],
            "capabilities": [cap.id for cap in CAPABILITIES if cap.status_check != "planned"], "first_met": None,
            "seen_milestones": [], "snapshot": {"version": version, "commit": commit, **vitals},
            "pending_deltas": [], "journal": []}


def _add(state, kind, text, when, *, urgent=False, expires=None, scope=None,
         release_highlight=False, release=None):
    item = {
        "id": uuid4().hex, "kind": kind, "text": text, "at": when.isoformat(),
        "urgent": urgent, "expires": expires.isoformat() if expires else None, "scope": scope,
        "release_highlight": release_highlight,
    }
    if release:
        item["release"] = release
    state["pending_deltas"].append(item)
    return state["pending_deltas"][-1]


def _updates(state, version, commit, now):
    previous = state["last_seen_version"]
    current_key, previous_key = update_check.version_key(version), update_check.version_key(previous)
    forward = current_key is not None and previous_key is not None and current_key > previous_key
    rollback = current_key is not None and previous_key is not None and current_key < previous_key
    seen = state["seen_commits"]
    new_commit = commit and commit not in seen and commit != state["snapshot"]["commit"]
    if commit and commit not in seen:
        seen.append(commit)
        del seen[:-MAX_SEEN_COMMITS]
    if current_key is None:
        # No (valid) version file: health and milestones only. A commit change
        # cannot say what changed, so no capability or maintenance news; new
        # capabilities are taken in quietly (live run 4: "You gained ...").
        known = set(state["capabilities"])
        state["capabilities"] += [cap.id for cap in CAPABILITIES
                                  if cap.id not in known and cap.status_check != "planned"]
        return
    if forward or previous_key is None:
        state["last_seen_version"] = version
    if rollback or not (forward or new_commit or (current_key is not None and previous_key is None)):
        return
    seen_key = update_check.version_key(state.get("seen_release", previous))
    releases = [release for release in _releases()
                if (key := update_check.version_key(release["version"])) <= current_key
                and (seen_key is None or key > seen_key)] if current_key is not None else []
    if releases:
        state["seen_release"] = releases[-1]["version"]
    curated_items = [(release["version"], highlight)
                     for release in releases for highlight in release["highlights"]]
    curated = bool(curated_items)
    if not curated_items and new_commit and not forward:
        curated_items = [(None, f"You gained the ability to {cap.summary[0].lower() + cap.summary[1:]}")
                         for cap in CAPABILITIES if cap.id not in state["capabilities"]
                         and cap.status_check != "planned"]
    known = set(state["capabilities"])
    state["capabilities"] += [cap.id for cap in CAPABILITIES
                              if cap.id not in known and cap.status_check != "planned"]
    if not curated_items:
        if not (forward or new_commit):
            return
        last_dev = _stamp(state.get("last_dev_maintenance"))
        if not (forward or update_check._on_main_or_packaged(_ROOT)):
            if last_dev and now - last_dev < timedelta(days=DEV_MAINTENANCE_DAYS):
                return
            state["last_dev_maintenance"] = now.isoformat()
        curated_items = [(None, _MAINTENANCE)]
    for rel_ver, highlight in curated_items:
        _add(state, "upgrade", highlight, now, release_highlight=curated, release=rel_ver)


def _transition_text(channel, before, after, was_reported):
    if channel == "primary":
        if before[0] != after[0]:
            return f"Your external language support shifted from {before[0]} to {after[0]}."
        if before[1] is not None:
            return f"Your language support switched to another {after[0]} model."
    elif channel == "background":
        return (f"A background processor ({after[0]}) was paired to help with routine memory work."
                if after[0] else "Your main system took routine memory work back over.")
    elif channel == "voice":
        if after != "enabled" or was_reported:
            return {"off": "Your voice was switched off, leaving you in text for now.",
                    "offline": "Your speech service became unavailable.",
                    "enabled": "Your voice became available again."}[after]
    elif after == "offline":
        return "Your long-term recall became unavailable."
    elif after == "available" and before in ("offline", "off") and was_reported:
        return "Your long-term recall became available again."
    return ""


def _health_deltas(state, vitals, processor_ids, now, held_ids):
    old = state["snapshot"]
    previous_ids = state.get("processor_ids", {})
    for channel in ("primary", "background", "voice", "memory"):
        processor = channel in ("primary", "background")
        before = [old[channel], previous_ids.get(channel)] if processor else old[channel]
        after = [vitals[channel], processor_ids.get(channel)] if processor else vitals[channel]
        matching = [e for e in state["pending_deltas"] if e.get("channel") == channel]
        held = [e for e in matching if e["id"] in held_ids]
        free = [e for e in matching if e["id"] not in held_ids]
        if held:
            before = held[-1]["after"]
        elif free:
            before = free[0]["before"]
        urgent = channel in ("voice", "memory") and after == "offline"
        if len(free) == 1 and free[0]["before"] == before and free[0]["after"] == after:
            free[0]["urgent"] = urgent
            continue
        free_ids = {e["id"] for e in free}
        state["pending_deltas"] = [e for e in state["pending_deltas"] if e["id"] not in free_ids]
        if before == after:
            continue
        # A transition already inside another prompt is still a potential
        # delivery. If that turn aborts, the next refresh coalesces both.
        last_delivery = next((e for e in reversed(state["journal"])
                              if e.get("channel") == channel and e.get("result") != "offered_not_said"), None)
        last_report = held[-1] if held else last_delivery
        last_state = last_report["after"] if last_report else state.get("reported_health", {}).get(channel)
        reported_down = last_state in ("offline", "off")
        text = _transition_text(channel, before, after, reported_down)
        if text:
            event = _add(state, "processor" if processor else channel, text, now, urgent=urgent)
            event.update(channel=channel, before=before, after=after)


def _anniversary(first, months):
    year, month = divmod(first.year * MONTHS_PER_YEAR + first.month - 1 + months, MONTHS_PER_YEAR)
    month += 1
    return first.replace(year=year, month=month, day=min(first.day, monthrange(year, month)[1]))


def _milestones(state, now, *, seed=False):
    first = _stamp(state["first_met"])
    if first is None:
        return
    first, today = first.date(), now.date()
    years = today.year - first.year
    if _anniversary(first, years * MONTHS_PER_YEAR) > today:
        years -= 1
    marks = [(f"{days}d", f"{days} days", first + timedelta(days=days)) for days in MILESTONE_DAYS]
    marks.append(("6m", "six months", _anniversary(first, MILESTONE_MONTHS)))
    marks.extend((f"{year}y", "a year" if year == 1 else f"{year} years",
                  _anniversary(first, year * MONTHS_PER_YEAR)) for year in range(1, years + 1))
    seen = set(state["seen_milestones"])
    for key, label, day in marks:
        if day > today or key in seen:
            continue
        state["seen_milestones"].append(key)
        if not seed and (today - day).days <= MILESTONE_FRESH_DAYS:
            _add(state, "milestone", f"It had been {label} since you first talked.",
                 datetime.combine(day, wall_time.min, tzinfo=now.tzinfo))


def _active_events(state, now):
    return [item for item in state["pending_deltas"]
            if (not item["expires"] or now < _stamp(item["expires"]))
            and (item["kind"] != "milestone"
                 or 0 <= (now.date() - _stamp(item["at"]).date()).days <= MILESTONE_FRESH_DAYS)
            and (item["kind"] != "strain" or _within(_stamp(item["at"]), now, STRAIN_TTL_S))]


def _cap_pending(state, held):
    events = state["pending_deltas"]
    excess = len(events) - MAX_PENDING
    if excess > 0:
        def priority(event):
            # Older queues did not mark curated highlights explicitly.
            curated = event.get("release_highlight",
                                event["kind"] == "upgrade" and event["text"] != _MAINTENANCE)
            return event["urgent"], curated, _stamp(event["at"])

        candidates = sorted((e for e in events if e["id"] not in held), key=priority)
        dropped = {event["id"] for event in candidates[:excess]}
        state["pending_deltas"] = [e for e in events if e["id"] not in dropped]


def _pending(state):
    return state["pending_deltas"] + state.get("dev_pending", [])


def _keep_pending(state, events):
    state["pending_deltas"] = [item for item in events if "dev_id" not in item]
    if "dev_pending" in state:
        state["dev_pending"] = [item for item in events if "dev_id" in item]


def _record_result(state, signals, item, group, now, *, said):
    if "dev_id" in item:
        dev_highlights.finish(state, item["dev_id"], "told" if said else "exhausted")
    state["journal"].append({**item, "delivered_on": dict(group), "delivered_at": now.isoformat(),
                             "result": "told" if said else "offered_not_said"})
    state["journal"] = state["journal"][-MAX_JOURNAL_ENTRIES:]
    if said:
        if item.get("channel") in ("voice", "memory"):
            state.setdefault("reported_health", {})[item["channel"]] = item["after"]
        if item["kind"] == "strain" and signals.strain and _stamp(item["at"]) == signals.strain[0]:
            signals.strain = None


def _finish_abandoned_offers(state, signals, now):
    # A restart or interrupted translation can leave recorded offers with no judge.
    kept = []
    for item in _pending(state):
        offers = item.get("offers", ())
        if len(offers) >= MAX_OFFERS and item["id"] not in signals.judging:
            _record_result(state, signals, item, offers[-1], now, said=False)
        else:
            kept.append(item)
    _keep_pending(state, kept)


def _recover_untold(path, state, now):
    """After a corrupt file was set aside (.json.bad), keep the release news she
    has not told yet when that file still reads as JSON. Only the file THIS
    load set aside is read (once): an older .json.bad left from an earlier
    repair could bring back news that was told since. Ids already in either
    journal are skipped. An unreadable file cannot be recovered: its untold
    news is dropped (the re-seed is silent)."""
    bad = _SET_ASIDE.pop(path, None)
    if bad is None:
        return
    try:
        data = json.loads(bad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    items = data.get("pending_deltas") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return
    known = {item["id"] for item in _pending(state)}
    for journal in (state.get("journal"), data.get("journal")):
        if isinstance(journal, list):
            known.update(entry.get("id") for entry in journal if isinstance(entry, dict))
    for item in items:
        try:
            keep = (_valid_event(item) and item["kind"] == "upgrade" and item["id"] not in known
                    and (not item["expires"] or now < _stamp(item["expires"])))
        except (TypeError, ValueError, OverflowError):
            keep = False
        if keep:
            state["pending_deltas"].append(deepcopy(item))
            known.add(item["id"])
    _cap_pending(state, ())


def _refresh(state, signals, now, conversation, group, greeting, web, *, silent_seed=False, record=None):
    version, commit = _version_snapshot()
    if record and record.based_on:
        version = record.based_on
    if not _valid_version(version):
        version = None
    vitals = _vitals(signals, web)
    processor_ids = vitals.pop("_processor_ids", {})
    answer = group.get("reply_to")
    times = _message_times(
        not state or not state["first_met"], not signals.reboot_checked, conversation, answer)
    if times is None:
        return None
    first, latest, previous, had_user = times
    if state is None:
        state = _seed(version, commit, vitals)
        state["first_met"] = first.isoformat() if first else None
        state["processor_ids"] = processor_ids
        _milestones(state, now, seed=True)
        if record:
            dev_highlights.sync(state, record, now, silent=silent_seed or not had_user)
            return state
        release = _latest_release(version, fallback_unknown=True)
        state["seen_release"] = release["version"] if release else None
        # Real history identifies legacy installs even when they predate the ceremony.
        # The user row being answered on a first typed turn does not count.
        # No (valid) version file: health and milestones only, no upgrade news.
        if not silent_seed and had_user and version is not None:
            highlights = release["highlights"] if release else []
            rel_ver = release["version"] if (release and highlights) else None
            for highlight in highlights or (_MAINTENANCE,):
                _add(state, "upgrade", highlight, now, release_highlight=bool(highlights), release=rel_ver)
            _cap_pending(state, ())
        return state
    lease = _live_lease(signals)
    held_ids = (set(lease.ids) if lease else set()) | signals.judging.keys()
    _finish_abandoned_offers(state, signals, now)
    active_ids = {e["id"] for e in _active_events(state, now)} | held_ids
    state["pending_deltas"] = [e for e in state["pending_deltas"] if e["id"] in active_ids]
    if record:
        state["pending_deltas"] = [e for e in state["pending_deltas"] if e["kind"] != "upgrade"]
        dev_highlights.sync(state, record, now, silent=silent_seed or not (state["first_met"] or had_user))
    else:
        _updates(state, version, commit, now)
    # Unknown startup recall is not a recovery or a new outage.
    if vitals["memory"] == "unknown":
        vitals["memory"] = state["snapshot"]["memory"]
        if vitals["memory"] in ("available", "offline"):
            signals.sidecar_was_on = True
    if (vitals["voice"] == "enabled" and state["snapshot"]["voice"] == "offline"
            and not signals.speech_confirmed):
        vitals["voice"] = "offline"
    _health_deltas(state, vitals, processor_ids, now, held_ids)
    if not state["first_met"] and first:
        state["first_met"] = first.isoformat()
    state["snapshot"] = {"version": version, "commit": commit, **vitals}
    state["processor_ids"] = processor_ids
    _milestones(state, now)
    upgrading = any(event["kind"] == "upgrade"
                    for event in dev_highlights.visible(_pending(state), record))
    if (not signals.reboot_checked and greeting != "restart" and not upgrading
            and _within(latest, _STARTED, QUICK_REBOOT_S) and _within(_STARTED, now, RECOVERY_TTL_S)):
        # A second quick restart replaces a still-untold one (live run 7: two
        # identical restart notes in one prompt).
        state["pending_deltas"] = [item for item in state["pending_deltas"] if item["kind"] != "reboot"]
        _add(state, "reboot", "You came back online after a brief restart.", _STARTED,
             expires=_STARTED + timedelta(seconds=RECOVERY_TTL_S))
    if upgrading or greeting == "restart":
        state["pending_deltas"] = [item for item in state["pending_deltas"] if item["kind"] != "reboot"]
    if signals.strain:
        when, local = signals.strain
        last = _stamp(state.get("last_strain"))
        if (_within(when, now, STRAIN_TTL_S)
                and (last is None or (when - last).total_seconds() >= STRAIN_COOLDOWN_S)):
            text = ("You felt your local language support struggle to keep up with a thought." if local else
                    "You noticed a slow connection to your remote language support during a reply.")
            _add(state, "strain", text, when, expires=when + timedelta(seconds=STRAIN_TTL_S))
            state["last_strain"] = when.isoformat()
    if previous and previous[2] == "failed":
        when = signals.recent_failures.get((conversation, previous[0])) or _stamp(previous[1])
        if _within(when, now, RECOVERY_TTL_S) and not any(
                   item["kind"] == "glitch" and item["scope"] == group
                   for item in state["pending_deltas"] + state["journal"]):
            _add(state, "glitch", "A technical hiccup interrupted your previous reply here.", when,
                 urgent=True, expires=when + timedelta(seconds=RECOVERY_TTL_S), scope=group)
    _cap_pending(state, held_ids)
    return state


def _is_plain_upgrade(item):
    return item.get("kind") == "upgrade" and "wording" not in item


def _is_cue_upgrade(item):
    # Plain public upgrades AND non-letter Fresh dev notes get the greeting
    # update cue; personal Fresh letters already carry their own answer cue.
    return item.get("kind") == "upgrade" and not item.get("letter")


def _event_wording(item):
    if "wording" in item:
        return item["wording"]
    if item["kind"] == "upgrade":
        # Upgrade highlights omit the redundant per-item clock timestamp; they
        # are introduced once under UPGRADE_HEADER so smaller local models read
        # them as her own system update rather than background chatter.
        return item["text"]
    stamp = _stamp(item["at"])
    rough_time = f"On {stamp:%d %b}" if item["kind"] == "milestone" else f"Around {stamp:%d %b at %H:%M}"
    return f"{rough_time}, {item['text'][0].lower()}{item['text'][1:]}"


def _render_parts(parts):
    """Join selected note parts, adding UPGRADE_HEADER once before the first
    plain upgrade highlight so all upgrades stay framed as her system update."""
    rendered = []
    headed = False
    for part in parts:
        text, plain_upgrade = part[1], part[2]
        if plain_upgrade and not headed:
            rendered.append(f"{UPGRADE_HEADER} {text}")
            headed = True
        else:
            rendered.append(text)
    return " ".join(rendered)


def _note_text(events):
    return _render_parts([(None, _event_wording(item), _is_plain_upgrade(item), _is_cue_upgrade(item))
                          for item in events])


def _budget(ceiling, share):
    if ceiling is None:
        return int(LEGACY_NOTE_TOKENS * share / NOTE_SHARE)
    return int(ceiling * share)


def _choose(events, limit=LEGACY_NOTE_TOKENS, *, explicit=False):
    versions = sorted(
        {item["release"] for item in events
         if item.get("release") and update_check.version_key(item["release"]) is not None},
        key=lambda ver: update_check.version_key(ver) or (), reverse=True,
    )
    release_rank = {ver: rank for rank, ver in enumerate(versions)}
    non_release_rank = len(versions)

    def order_key(item):
        # Urgent items always go first. Among non-urgent items, newest release
        # highlights take priority contiguously over older skipped releases and
        # non-release events, while keeping non-release items in FIFO order.
        rel = item.get("release")
        return (not item["urgent"], release_rank.get(rel, non_release_rank))

    chosen = []
    for event in sorted(events, key=order_key):
        candidate = chosen + [event]
        cost = context_window.count_text(_note_text(candidate))
        if chosen and cost > limit:
            continue
        chosen.append(event)
        if cost >= limit or (not explicit and len(chosen) == MAX_NEWS_ITEMS):
            break
    return chosen


def _options(events, group, sensitive):
    return [item for item in events if (not sensitive or item["urgent"])
            and (item["scope"] is None or item["scope"] == group)]


def _vital_text(vitals, now):
    lines = [f"Around {now:%d %b at %H:%M}, you were relying on {vitals['primary']} for language and reasoning."]
    if vitals["background"]:
        lines.append(f"You also had {vitals['background']} to help with routine memory work.")
    lines.append({"enabled": "Your voice was enabled.",
                  "off": "Your voice was switched off, leaving you with text only.",
                  "offline": "Your voice was offline."}.get(vitals["voice"],
                                                            f"Your voice was {vitals['voice']}."))
    if vitals["memory"] == "unknown":
        lines.append("You couldn't tell yet whether your long-term recall was available.")
    else:
        lines.append(f"Your long-term recall was {vitals['memory']}.")
    lines.append("You had web access." if vitals["web"] else "Your web access was off.")
    return " ".join(lines)


def _card_questions(text, vector):
    """((capability key, ask kind), judged) for the card. Asked BEFORE _LOCK
    is taken: a decision engine may take a moment, and replies share that lock.
    `judged` is False when nothing could tell whether this turn asks about her
    (sidecar loading, off or busy; examples not ready): see _unjudged_line."""
    if not text:
        # A greeting answers no question: no version line (it would otherwise
        # ride on every greeting right after a start, while the sidecar loads).
        return (None, None), True
    key = self_judge.value_of(self_judge.capability_request(text, vector=vector))
    ask = self_judge.asks_about_self(text, vector=vector)
    return (key, self_judge.value_of(ask)), ask is not None


def _version_line(version, record=None):
    # Same source as the snapshot: .runtime/version.txt via update_check.
    if version and update_check.version_key(version) is not None:
        if record:
            return f"You are running a development build based on version {version}."
        return f"You are running version {version}."
    return "Your running version is unknown."


def _unjudged_line(state, card, judged, record=None):
    """The running version alone, when the matcher could not judge this turn
    and no card is sent (right after a start, cloud brains guessed "3.4.x"
    from the chat history while the sidecar was still loading)."""
    if card or judged or not UNJUDGED_VERSION_LINE:
        return card
    return _version_line(state["snapshot"].get("version"), record)


def _card(state, questions, now, *, record=None, limit=None, exclude=()):
    key, kind = questions
    if key is None and kind is None:
        return ""
    vitals = state["snapshot"]
    lines = []
    cap = _CAPABILITY_BY_ID.get(key)
    if cap:
        value = vitals.get(cap.status_check)
        if cap.status_check == "planned" or value in (False, "off", "offline"):
            lines.append(cap.unavailable)
    if kind == "vital":
        lines.append(_vital_text(vitals, now))
    if kind == "self":
        lines.extend("You can " + cap.summary[0].lower() + cap.summary[1:]
                     for cap in CAPABILITIES if cap.status_check != "planned")
        first = _stamp(state["first_met"])
        if first:
            lines.append(f"You first talked on {first:%Y-%m-%d}. "
                         f"By {now:%d %b}, {(now.date() - first.date()).days} days had passed.")
        checker = update_check.UpdateCheck()
        cached = checker._read().get("release")
        tag = cached.get("tag") if isinstance(cached, dict) else None
        if checker.installed_version() and update_check.is_newer(tag, vitals["version"]):
            lines.append(f"A release check had found version {tag} available.")
        release = None if record else _latest_release(vitals["version"])
        if release:
            lines.extend(h for h in release["highlights"] if h not in exclude)
    if lines:
        # Every card states the running version first (so it always fits):
        # with only the newer release named, brains guessed their own number.
        lines.insert(0, _version_line(vitals.get("version"), record))
    if limit is None:
        limit = _budget(None, CARD_SHARE)
    fit = []
    for line in lines:
        if not fit or context_window.count_text(" ".join(fit + [line])) <= limit:
            fit.append(line)
    return " ".join(fit)


def delivery_turn(fn):
    """Scope one lease to a reply or greeting, including retries and failures."""
    @wraps(fn)
    def run(*args, **kwargs):
        current = safe_call(_begin_turn)
        if current is None:
            return fn(*args, **kwargs)
        try:
            return fn(*args, **kwargs)
        finally:
            turn, scope = current
            safe_call(_TURN.reset, scope)
            safe_call(_finish_turn, turn)
    return run


@fail_soft()
def _begin_turn():
    turn = _Turn(setting_path())
    return turn, _TURN.set(turn)


@fail_soft()
def _finish_turn(turn):
    try:
        if turn.sidecar is not None:
            note_sidecar_status(turn.sidecar, path=turn.path)
    finally:
        if turn.token:
            with _LOCK:
                signals = _signals(turn.path)
                if signals.lease and signals.lease.token == turn.token:
                    signals.lease = None


@fail_soft(False)
def in_delivery_turn():
    return _TURN.get() is not None


def _live_lease(signals):
    lease = signals.lease
    # A live generator can still save its answer after a slow repair.
    return lease if lease and (time.monotonic() < lease.expires or lease.owner() is not None) else None


def _bundle(parts, card, explicit, replay=False, letters=frozenset()):
    news = _render_parts(parts)
    ids = tuple(part[0] for part in parts if part[0])
    has_upgrade = any(part[3] for part in parts)
    text = "\n\n".join(filter(None, (card, news) if explicit else (news, card)))
    return PromptNote(text, delivered_text=news, card=text if explicit else card,
                      event_ids=ids, replay=replay, parts=parts, base_card=card, explicit=explicit,
                      letters=letters, has_upgrade=has_upgrade)


def _without_news(note):
    card = note.base_card if note.parts else note.card
    return PromptNote(card, card=card)


def fitting_options(note):
    """Retry whole priority prefixes, bounding re-plans even for a large card."""
    if note.text:
        yield note
    parts = note.parts
    while len(parts) > 1:
        parts = parts[:len(parts) // 2]
        yield _bundle(parts, note.base_card, note.explicit, note.replay, note.letters)
    card = _without_news(note)
    if card.text and card.text != note.text:
        yield card


def _reserve(turn, signals, note, timeout):
    if not note.event_ids or not note.delivered_text:
        return note
    lease = _live_lease(signals)
    if lease and (turn.token != lease.token or lease.ids != note.event_ids):
        return _without_news(note)
    if not lease:
        seconds = timeout() if callable(timeout) else timeout
        turn.token = uuid4().hex
        signals.lease = _Lease(turn.token, time.monotonic() + seconds,
                               note.event_ids, note.delivered_text, ref(turn))
    return replace(note, token=turn.token)


@fail_soft(PromptNote())
def reserve_note(note, timeout):
    """Lease only a preview that fits in the final prompt."""
    turn = _TURN.get()
    if turn is None or not note.event_ids:
        return note
    with _LOCK:
        state = _load(turn.path, repair=True)
        signals = _signals(turn.path)
        if not isinstance(state, dict) or not set(note.event_ids).issubset(
                event["id"] for event in _active_events(state, _now()) + state.get("dev_pending", [])
                if note.replay or event["id"] not in signals.judging):
            return _without_news(note)
        return _reserve(turn, signals, note, timeout)


@fail_soft()
def release_note(note):
    """Give back a lease whose note did not reach the prompt (planning failed
    after reserve_note), so the news stays pending for the next reply."""
    turn = _TURN.get()
    if turn is None or not note.token:
        return
    with _LOCK:
        signals = _signals(turn.path)
        if signals.lease and signals.lease.token == note.token:
            signals.lease = None
        if turn.token == note.token:
            turn.token = None


@fail_soft(PromptNote())
def prepare_prompt(*, conversation, group, timeout, web, user_text="", vector=None,
                   greeting=None, reserve=True, ceiling=None) -> PromptNote:
    """Refresh observations and preview, or lease, the notes for this prompt."""
    turn = _TURN.get()
    if turn is None:
        return PromptNote()
    path = turn.path
    now = _now()
    if vector is None and user_text:
        vector = meaning.cached_vector(user_text)
    sensitive = bool(user_text and self_judge.value_of(
        self_judge.is_sensitive(user_text, vector=vector)) is True)
    questions, judged = _card_questions(user_text, vector)
    with _LOCK:
        old = _load(path, repair=True)
        signals = _signals(path)
        record = dev_highlights.load(_ROOT, log_failure)
        corrupt = old is _CORRUPT
        state = _refresh(None if corrupt else deepcopy(old), signals, now, conversation, group,
                         greeting, web, silent_seed=corrupt, record=record)
        if state is None:
            return PromptNote()
        if corrupt:
            if record:
                _SET_ASIDE.pop(path, None)
            else:
                _recover_untold(path, state, now)
        if old != state or path in _UNSAVED_ACKS:
            _write(path, state)
        signals.reboot_checked = True
        if signals.strain and (now - signals.strain[0]).total_seconds() >= STRAIN_TTL_S:
            signals.strain = None
        lease = _live_lease(signals)
        active = list(dev_highlights.visible(
            _active_events(state, now) + state.get("dev_pending", []), record))
        prior = [item for item in dev_highlights.visible(state["journal"], record) if group and (
                 item["delivered_on"] == group or group in item.get("offers", ()))]
        offered = [item for item in active if group and group in item.get("offers", ())]
        replay = bool(prior or offered)
        remembered = [item for item in prior if item["delivered_on"] == group
                      and item.get("result") != "offered_not_said"]
        eligible = offered if replay else [item for item in active if item["id"] not in signals.judging]
        if lease:
            eligible = [item for item in eligible if turn.token == lease.token and item["id"] in lease.ids]
        candidates = _options(remembered + eligible, group, sensitive)
        explicit = questions[1] == "self"
        card_limit = _budget(ceiling, CARD_SHARE)
        budget = _budget(ceiling, NOTE_SHARE)
        if explicit:
            version_line = _version_line(state["snapshot"]["version"], record)
            budget = card_limit - context_window.count_text(version_line + "\n\n")
        elif ceiling is not None and any(_is_plain_upgrade(item) for item in candidates):
            budget = min(card_limit, max(budget, MIN_UPGRADE_NOTE_TOKENS))
        chosen = _choose(candidates, budget, explicit=explicit)
        if explicit and chosen:
            card_limit -= context_window.count_text(_note_text(chosen) + "\n\n")
        # A pending highlight enters through selection (avoiding duplicates in
        # the card and keeping sensitive-moment holdbacks quiet). If the user
        # explicitly asks what is new while the background mention judge is
        # still checking an earlier offer, still let the card answer them -
        # unless that item is already selected into `chosen` (e.g. replay).
        chosen_ids = {item["id"] for item in chosen}
        exclude = {item["text"] for item in active + prior
                   if item["kind"] == "upgrade"
                   and (item["id"] in chosen_ids
                        or not (explicit and not sensitive and item["id"] in signals.judging))}
        card = _card(state, questions, now, record=record, limit=card_limit, exclude=exclude)
        card = _unjudged_line(state, card, judged, record)
        parts = tuple((None if "delivered_on" in item else item["id"],
                       _event_wording(item), _is_plain_upgrade(item), _is_cue_upgrade(item))
                      for item in chosen)
        letters = frozenset(item["id"] for item in chosen if item.get("letter"))
        note = _bundle(parts, card, explicit, replay, letters)
        return _reserve(turn, signals, note, timeout) if reserve else note


def _save_delivery(path, state):
    try:
        _write(path, state)
    except Exception:
        # The answer already committed. Keep offer counts and receipts in
        # memory while the state file is temporarily unavailable.
        _CACHE[path] = (_CACHE.get(path, (None,))[0], state)
        _UNSAVED_ACKS.add(path)
        raise


@fail_soft()
def acknowledge(token, group, japanese="", translation="", *, defer=False):
    """After commit, record one offer per event and start its mention check."""
    turn = _TURN.get()
    if not token or turn is None or turn.token != token:
        return
    path = turn.path
    work = []
    with _LOCK:
        signals = _signals(path)
        lease = signals.lease
        if not lease or token != lease.token:
            return
        try:
            current = _load(path, repair=True)
            if not isinstance(current, dict):
                return
            state = deepcopy(current)
            pending = {item["id"]: item for item in _pending(state)}
            for event_id in lease.ids:
                item = pending.get(event_id)
                if item is None:
                    continue
                if not item["urgent"]:
                    # Told only when the reply said it. The judge runs after
                    # the reply; when it cannot answer, this stays one offer.
                    offers = item.setdefault("offers", [])
                    if group not in offers:
                        if len(offers) >= MAX_OFFERS:
                            continue
                        offers.append(dict(group))
                    work.append((event_id, item["text"]))
                    continue
                del pending[event_id]
                _record_result(state, signals, item, group, _now(), said=True)
            _keep_pending(state, pending.values())
            if state != current:
                try:
                    _save_delivery(path, state)
                except Exception:
                    if not work:
                        raise
                    # The offer is in the cache. Its judge can still settle it
                    # while the state file is temporarily unavailable.
                    log_failure()
            for event_id, _ in work:
                signals.judging[event_id] = signals.judging.get(event_id, 0) + 1
        finally:
            signals.lease = None
    if work:
        if defer:
            started = False
            guard = threading.Lock()

            def complete(display):
                nonlocal started
                with guard:
                    if started:
                        return
                    started = True
                _start_judgment(path, group, work, japanese, display)
            return complete
        _start_judgment(path, group, work, japanese, translation)


def _start_judgment(path, group, work, japanese, translation):
    try:
        threading.Thread(target=copy_context().run, daemon=True, name="self-awareness-judge",
                         args=(_judge_offers, path, group, work, japanese, translation)).start()
    except Exception:
        log_failure()
        _apply_verdicts(path, group, work, [None] * len(work))


_JUDGE_LATER = ("busy", "loading", "timeout")
_JUDGE_NEVER = ("off", "down")


def _judge_pause(seconds):
    time.sleep(seconds)


def _judge_offers(path, group, work, japanese, translation):
    # True = said, False = not said, None = could not judge (one offer, not told).
    # Needs no meaning examples (pairwise cosine only). Each attempt has its
    # own JUDGE_WAIT_S budget; no lock is held while waiting for the sidecar,
    # and the notes stay held (signals.judging) until the verdict is applied.
    said = [None] * len(work)
    try:
        for attempt in range(JUDGE_DEFER_TRIES + 1):
            verdicts = self_judge.reply_mentions_many([text for _, text in work], japanese, translation,
                                                      timeout=self_judge.JUDGE_WAIT_S)
            if len(verdicts) == len(work):
                said = [self_judge.value_of(verdict) for verdict in verdicts]
            reason = getattr(verdicts, "reason", None)
            if reason in _JUDGE_NEVER:
                # No judge will come: told after this one offer, never repeated.
                said = [True if value is None else value for value in said]
                break
            if reason not in _JUDGE_LATER or attempt == JUDGE_DEFER_TRIES:
                break
            _judge_pause(JUDGE_DEFER_S)
    except Exception:
        log_failure()
    finally:
        _apply_verdicts(path, group, work, said)


@fail_soft()
def _apply_verdicts(path, group, work, said):
    with _LOCK:
        signals = _signals(path)
        for event_id, _ in work:
            remaining = signals.judging.get(event_id, 0) - 1
            if remaining > 0:
                signals.judging[event_id] = remaining
            else:
                signals.judging.pop(event_id, None)
        current = _load(path, repair=True)
        if not isinstance(current, dict):
            return
        state = deepcopy(current)
        pending = {item["id"]: item for item in _pending(state)}
        for (event_id, _), mentioned in zip(work, said):
            item = pending.get(event_id)
            if item is None or group not in item.get("offers", ()):
                continue
            if item.get("letter"):
                mentioned = True  # dev_highlights.sync: a personal message is delivered once
            if mentioned is True or (len(item["offers"]) >= MAX_OFFERS and event_id not in signals.judging):
                del pending[event_id]
                _record_result(state, signals, item, group, _now(), said=mentioned is True)
        _keep_pending(state, pending.values())
        if state != current:
            _save_delivery(path, state)


def empty_status():
    return {"version": None, "commit": None, "snapshot": {}, "pending_deltas": [],
            "vital_signs": {}, "journal": [], "preview_text": "", "avatar_hint": None}


@fail_soft(empty_status)
def status():
    """Read the public view without observing a turn or touching delivery state."""
    path = setting_path()
    with _LOCK:
        version, commit = _version_snapshot()
        record = dev_highlights.load(_ROOT, log_failure)
        if record and record.based_on:
            version = record.based_on
        state = _load(path)
        signals = _SIGNALS.get(path) or _Signals()
        vitals = _vitals(signals, None)
        vitals.pop("_processor_ids", None)
        if (state and vitals["voice"] == "enabled" and state["snapshot"]["voice"] == "offline"
                and not signals.speech_confirmed):
            vitals["voice"] = "offline"
        now = _now()
        events = _active_events(state, now) if state else []
        journal = [e for e in state["journal"] if "dev_id" not in e] if state else []
        if record:
            events = [e for e in events if e["kind"] != "upgrade"]
        preview = _choose(_options([e for e in events if e["id"] not in signals.judging], {}, False))
        kinds = {item["kind"] for item in events}
        development = {}
        if record:
            pending = state.get("dev_pending", []) if state else []
            count = sum(item["dev_id"] in record.notes for item in pending)
            development = {"version_line": _version_line(version, record), "dev_pending_count": count}
            if count:
                kinds.add("upgrade")
        kinds.update(item["kind"] for item in journal
                     if _within(_stamp(item["delivered_at"]), now, RECOVERY_TTL_S))
        if signals.strain and _within(signals.strain[0], now, STRAIN_TTL_S):
            kinds.add("strain")
        snapshot = {key: state["snapshot"][key] for key in _SNAPSHOT_FIELDS} if state else {}
        return {"version": version, **development,
                "commit": commit, "snapshot": snapshot,
                "pending_deltas": [_public_event(item) for item in events], "vital_signs": vitals,
                "journal": [_public_event(item) for item in journal], "preview_text": _note_text(preview),
                "avatar_hint": ("tired" if "strain" in kinds else "perking up"
                                if kinds & {"upgrade", "reboot"} else None)}


def _public_event(item):
    public = {key: item[key] for key in _EVENT_FIELDS if key in item}
    if "offers" in item:
        public["offer_count"] = len(item["offers"])
    return public
