"""Learned token estimates for connections without an exact token counter.

Learn the ratio of reported to estimated input tokens on text-only calls.
Keep the prompt composition alongside the ratio so very different inputs
can fall back to the original estimate. No message text is persisted.
"""

import json
import math
import os
import re
import threading
import time

# TUNABLES
MIN_SAMPLES = 3           # replies before a learned ratio is used
SMOOTHING = 0.3           # weight of the newest reply in the running ratio
SAFETY_MARGIN = 0.15      # the learned ratio is raised by this share before use
RATIO_STEP = 0.05         # the ratio in use moves only in steps of this size
# A change of context cap alone can shift the prose share by ~20 points
# as history gives way to fixed instructions. Keep a partial guard there.
FULL_TRUST_SHIFT = 0.18
NO_TRUST_SHIFT = 0.40
DENSE_RUN = 40
DENSE_DIGITS = 8
DENSE_SYMBOL_SHARE = 0.20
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
    return f"v2|{(base_url or '').strip().rstrip('/').lower()}|{(model or '').strip().lower()}"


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
            mix = tuple(float(x) for x in entry["mix"])
            if len(mix) != 3 or not all(0 <= x <= 1 for x in mix) or not math.isclose(sum(mix), 1):
                continue
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        if MIN_RATIO <= ratio <= MAX_RATIO and samples > 0:
            _ratios[str(key)] = {"ratio": ratio, "samples": samples, "mix": mix,
                                 "applied": applied if isinstance(applied, (int, float))
                                 and MIN_RATIO <= applied <= MAX_RATIO else None}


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


def profile(base_url, model):
    with _lock:
        _load()
        entry = _ratios.get(_key(base_url, model))
        if entry and entry["samples"] >= MIN_SAMPLES and entry["applied"]:
            return entry["applied"], entry["mix"]
    return None


def ratio(base_url, model):
    saved = profile(base_url, model)
    return saved[0] if saved else None


def invalidate(base_url, model):
    with _lock:
        _load()
        if _ratios.pop(_key(base_url, model), None) is not None:
            _save(time.monotonic())


_DENSE = re.compile(r"[!-~]{%d,}|[0-9]{%d,}" % (DENSE_RUN, DENSE_DIGITS))
_SYMBOLS = re.compile(r"[^a-zA-Z0-9\s]", re.ASCII)


def parts(text):
    """Character counts. Classify ASCII by line so prose cannot hide pasted data."""
    prose = dense = 0
    for line in text.splitlines(keepends=True):
        ascii_line = line if line.isascii() else line.encode("ascii", "ignore").decode()
        n = len(ascii_line)
        if not n:
            continue
        if (_DENSE.search(ascii_line) or (n >= 8 and
                len(_SYMBOLS.findall(ascii_line)) >= n * DENSE_SYMBOL_SHARE)):
            dense += n
        else:
            prose += n
    return prose, dense, len(text) - prose - dense


def composition(texts):
    counts = [0, 0, 0]
    for text in texts:
        for i, value in enumerate(parts(text)):
            counts[i] += value
    total = sum(counts)
    return tuple(n / total for n in counts) if total else (1., 0., 0.)


def adjusted(ratio, learned, current):
    if ratio >= 1 or learned is None:
        return ratio
    shift = max(abs(a - b) for a, b in zip(learned, current))
    trust = min(1., max(0., (NO_TRUST_SHIFT - shift) / (NO_TRUST_SHIFT - FULL_TRUST_SHIFT)))
    return ratio if trust == 1 else 1 - trust * (1 - ratio)


def _stepped(value):
    """Round up to the next RATIO_STEP (rounding up is the safe side)."""
    return round(math.ceil(round(value / RATIO_STEP, 6)) * RATIO_STEP, 4)


def record(base_url, model, ascii_guess, nonascii_guess, real, *, mix=None, estimated=None):
    guessed = ascii_guess + nonascii_guess
    if guessed <= 0 or not real or real < MIN_PROMPT_TOKENS:
        return
    if mix is None:
        ascii_chars = ascii_guess * 2
        share = ascii_chars / (ascii_chars + nonascii_guess / 2)
        mix = (share, 0., 1 - share)
    sample = min(MAX_RATIO, max(MIN_RATIO, real / guessed))
    key = _key(base_url, model)
    with _lock:
        _load()
        entry = _ratios.get(key)
        if entry is None:
            entry = _ratios[key] = {"ratio": sample, "samples": 1, "applied": None, "mix": mix}
        else:
            def blend(a, b):
                return a * (1 - SMOOTHING) + b * SMOOTHING

            entry["ratio"] = round(blend(entry["ratio"], sample), 4)
            entry["mix"] = tuple(map(blend, entry["mix"], mix))
            entry["samples"] = min(entry["samples"] + 1, 10_000)
        now = time.monotonic()
        applied = entry["applied"]
        under = real > (estimated if estimated is not None else guessed * (applied or 1))
        if under:
            entry["ratio"] = max(entry["ratio"], sample)
        if entry["samples"] >= MIN_SAMPLES:
            target = _stepped(min(MAX_RATIO, entry["ratio"] * (1 + SAFETY_MARGIN)))
            if applied is None or target > applied or applied - target >= 2 * RATIO_STEP:
                entry["applied"] = target
        if under or entry["samples"] == MIN_SAMPLES or now - _last_save >= SAVE_INTERVAL:
            _save(now)


def forget():
    """Drop what is in memory (tests; the next call reloads the file)."""
    global _ratios, _last_save
    with _lock:
        _ratios = None
        _last_save = 0.0
