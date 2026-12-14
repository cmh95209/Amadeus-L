"""Learned token estimates for connections without an exact token counter.

Cloud services offer no quick local token count, so prompt planning guesses
from characters (context_window._estimate_text): one token per two ASCII
characters, two per other character. That guess is meant to be too high, and
for Japanese, Chinese and other non-ASCII text it is about twice the real
count, so plans keep fewer chat lines than the room allows. After each reply
the service reports how many tokens it really read; this module learns, per
connection and model, how much of the NON-ASCII guess is real.

Only the non-ASCII part is scaled. ASCII text (English, code, JSON) keeps the
plain guess, because dense ASCII can cost far more per character than prose.
When learning, ASCII is assumed to cost at least ASCII_REAL_SHARE of its
guess, so the learned ratio errs high (safe), never low. The ratio is used
only after MIN_SAMPLES replies, moves in RATIO_STEP steps (so the plan, and
the prompt start providers reuse, does not shift on every reply), and is kept
in data/token_ratios.json so a restart does not fall back to the old guess.
Only text prompts teach it (picture and video costs are fixed numbers).
"""

import json
import math
import os
import threading
import time

# TUNABLES
MIN_SAMPLES = 3           # replies before a learned ratio is used
SMOOTHING = 0.3           # weight of the newest reply in the running ratio
SAFETY_MARGIN = 0.15      # the learned ratio is raised by this share before use
RATIO_STEP = 0.05         # the ratio in use moves only in steps of this size
ASCII_REAL_SHARE = 0.4    # ASCII is assumed to cost at least this share of its guess
MIN_NONASCII_SHARE = 0.3  # learn only when non-ASCII is at least this share of the guess
MIN_RATIO = 0.25          # a sample is clamped into [MIN_RATIO, MAX_RATIO]
MAX_RATIO = 1.5
MIN_PROMPT_TOKENS = 500   # smaller prompts say little about the ratio
SAVE_INTERVAL = 60.0      # seconds between saves of the ratios file
# The launcher selects the app home before importing the backend. A test
# copy can share source code with another installation but has its own data.
_START_DIR = os.getcwd()
PATH = None  # explicit file override for isolated tests

_lock = threading.Lock()
_ratios = None            # key -> {"ratio": float, "samples": int}
_last_save = 0.0
_loaded_path = None


def _path():
    if PATH is not None:
        return os.fspath(PATH)
    import memory  # memory imports context_window, which imports this module
    database = os.path.join(_START_DIR, memory.PATH_TO_MEMORY)
    return os.path.join(os.path.dirname(database), "token_ratios.json")


def _key(base_url, model):
    return f"{(base_url or '').strip().rstrip('/').lower()}|{(model or '').strip().lower()}"


def _load():
    global _ratios, _loaded_path, _last_save
    path = _path()
    if _ratios is not None and _loaded_path == path:
        return
    _loaded_path = path
    _last_save = 0.0
    _ratios = {}
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return
    if not isinstance(data, dict):
        return
    for key, entry in data.items():
        try:
            ratio = float(entry["ratio"])
            samples = int(entry["samples"])
            applied = entry.get("applied")
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        if MIN_RATIO <= ratio <= MAX_RATIO and samples > 0:
            _ratios[str(key)] = {"ratio": ratio, "samples": samples,
                                 "applied": float(applied) if isinstance(applied, (int, float)) else None}


def _save(now):
    global _last_save
    _last_save = now
    try:
        # Use the same home as _load even if a caller changes the path mid-save.
        folder = os.path.dirname(_loaded_path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        temp = _loaded_path + ".tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(_ratios, handle, indent=1, sort_keys=True)
        os.replace(temp, _loaded_path)
    except OSError as exc:
        print("[Amadeus] Could not save learned token ratios:", type(exc).__name__)


def ratio(base_url, model):
    """The multiplier for the NON-ASCII part of the character guess, or None
    while still learning."""
    with _lock:
        _load()
        entry = _ratios.get(_key(base_url, model))
        if not entry or entry["samples"] < MIN_SAMPLES:
            return None
        return entry.get("applied")


def _stepped(value):
    """Round up to the next RATIO_STEP (rounding up is the safe side)."""
    return round(math.ceil(round(value / RATIO_STEP, 6)) * RATIO_STEP, 4)


def record(base_url, model, ascii_guess, nonascii_guess, real):
    """Learn from one reply: the plain character guess for the prompt that was
    sent, split into its ASCII and non-ASCII parts, and the prompt tokens the
    service reported for it."""
    guessed = ascii_guess + nonascii_guess
    if (not nonascii_guess or not real or real < MIN_PROMPT_TOKENS
            or nonascii_guess < guessed * MIN_NONASCII_SHARE):
        return
    sample = min(MAX_RATIO, max(MIN_RATIO, (real - ascii_guess * ASCII_REAL_SHARE) / nonascii_guess))
    key = _key(base_url, model)
    with _lock:
        _load()
        entry = _ratios.get(key)
        if entry is None:
            entry = _ratios[key] = {"ratio": sample, "samples": 1, "applied": None}
        else:
            entry["ratio"] = round(entry["ratio"] * (1 - SMOOTHING) + sample * SMOOTHING, 4)
            entry["samples"] = min(entry["samples"] + 1, 10_000)
        if entry["samples"] >= MIN_SAMPLES:
            target = _stepped(min(MAX_RATIO, entry["ratio"] * (1 + SAFETY_MARGIN)))
            applied = entry.get("applied")
            # Move only by whole steps; a small drift keeps the ratio in use.
            if applied is None or target > applied or applied - target >= 2 * RATIO_STEP:
                entry["applied"] = target
        now = time.monotonic()
        if entry["samples"] == MIN_SAMPLES or now - _last_save >= SAVE_INTERVAL:
            _save(now)


def forget():
    """Drop what is in memory (tests; the next call reloads the file)."""
    global _ratios, _last_save
    with _lock:
        _ratios = None
        _last_save = 0.0
