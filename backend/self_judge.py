"""Decisions used by self-awareness.

The local embedder is the baseline. To try a decision model later, register
one callable that accepts a decision name and its inputs in `_ENGINES`, then
select it with `ENGINE`. A missing answer or an engine error uses the baseline.
"""
from itertools import islice
import re

import meaning
import moment_recall

# ---- TUNABLES ----
ENGINE = "meaning"
AWARENESS_EMBED_WAIT_S = 1.5
# Measured 2026-12-12: best line by mean Japanese/translation cosine.
# 66/70 correct, with one false "told".
SAID_MIN = 0.58

_ENGINES = {}
_NOTE_LINES = re.compile(r"\s*\n\s*|(?<=[.!?])\s+|(?<=[。！？])\s*")


def available():
    """Whether a decision engine can be tried now."""
    return ENGINE in _ENGINES or meaning.available()


def _try_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception:
        return None


def _preferred(decision, *args, **kwargs):
    engine = _ENGINES.get(ENGINE)
    return _try_call(engine, decision, *args, **kwargs) if engine is not None else None


def _decide(decision, baseline, *args, **kwargs):
    result = _preferred(decision, *args, **kwargs)
    return _try_call(baseline, *args, **kwargs) if result is None else result


def _vector(text, vector):
    # Chat has already tried recall and the bounded foreground embedder slot.
    return meaning.cached_vector(text) if vector is None else vector


def _meaning_ask(text, vector, *, allow_borderline):
    vector = _vector(text, vector)
    if vector is not None:
        return meaning.awareness_kind(text, vector=vector, allow_borderline=allow_borderline)


def asks_about_self(text, vector=None, *, allow_borderline=False):
    """Return 'self', 'vital', or None. Borderline health is opt-in."""
    return _decide("asks_about_self", _meaning_ask, text, vector, allow_borderline=allow_borderline)


def _meaning_capability(text, vector):
    vector = _vector(text, vector)
    if vector is not None:
        return meaning.capability_request(text, vector=vector)


def capability_request(text, vector=None):
    """Return the requested capability key when the request is clear."""
    return _decide("capability_request", _meaning_capability, text, vector)


def _meaning_sensitive(text_or_vector, *, vector):
    data = _vector(text_or_vector, vector) if isinstance(text_or_vector, str) else text_or_vector
    return moment_recall.sensitive_vector(data)


def is_sensitive(text_or_vector, *, vector=None):
    """Return whether the turn should hold ordinary announcements."""
    return _decide("is_sensitive", _meaning_sensitive, text_or_vector, vector=vector)


def _note_lines(note):
    texts = (note,) if isinstance(note, str) else note if isinstance(note, (list, tuple)) else ()
    return tuple(line.strip() for text in texts if isinstance(text, str)
                 for line in _NOTE_LINES.split(text) if line.strip())


def _meaning_mentions(notes, reply_jp, reply_translation):
    lines = [line.strip() for line in (reply_jp, reply_translation)
             if isinstance(line, str) and line.strip()]
    scores, _ = meaning.response_similarities(
        lines, [line for note in notes for line in note], timeout=AWARENESS_EMBED_WAIT_S)
    if scores is None or len(scores) != sum(map(len, notes)):
        return None
    scores = iter(scores)
    return [max(islice(scores, len(note))) >= SAID_MIN for note in notes]


def reply_mentions_many(notes, reply_jp, reply_translation):
    """Judge each note separately with one batched baseline embedder request."""
    notes = [_note_lines(note) for note in notes]
    answers = [_preferred("reply_mentions", note, reply_jp, reply_translation) if note else None
               for note in notes]
    missing = [index for index, answer in enumerate(answers) if answer is None and notes[index]]
    if missing:
        fallback = _try_call(_meaning_mentions, [notes[index] for index in missing],
                             reply_jp, reply_translation)
        if fallback is not None:
            for index, answer in zip(missing, fallback):
                answers[index] = answer
    return answers


def reply_mentions(note_lines, reply_jp, reply_translation):
    """Return whether any note line meets the threshold across the reply."""
    answer, = reply_mentions_many([note_lines], reply_jp, reply_translation)
    return answer
