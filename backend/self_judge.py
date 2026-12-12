"""Decisions used by self-awareness.

Four questions, each answered with a small `Judgement` (value, confidence
0-1, source) or None when nothing can judge right now:

    asks_about_self     choice  ("self", "vital", "none")
    capability_request  choice  (capability keys..., "none")
    is_sensitive        bool
    reply_mentions      bool    (one per note)

The local embedder (meaning.py) is the baseline and the fallback. An engine is
one callable registered in `_ENGINES` and picked with `ENGINE`:

    engine(question_id, kind, state, options) -> Judgement | None

`kind` is "bool" or "choice"; `state` is the user's text (asks_about_self,
capability_request, is_sensitive) or {"note": lines, "reply": (japanese,
translation)} (reply_mentions); `options` is the choice tuple (empty for
"bool"). None, an error or an answer outside `options` uses the baseline.

Engines are never called while self_awareness._LOCK is held (prepare_prompt
asks its questions before taking the lock; moved out of `_card` because it was
cheap), but asks_about_self / capability_request / is_sensitive run inside the
reply: an engine must not block and must answer within AWARENESS_EMBED_WAIT_S
(it gets no timeout argument), else return None. reply_mentions runs after the
reply, within JUDGE_WAIT_S.

When decision_engine.py lands, register it here; meaning.py stays the
fallback; do not add a second engine registry.
"""
from dataclasses import dataclass
from itertools import islice
import re
import time

import meaning
import moment_recall

# ---- TUNABLES ----
ENGINE = "meaning"
AWARENESS_EMBED_WAIT_S = 1.5   # in-reply waits (never longer than this per reply)
JUDGE_WAIT_S = 10.0            # the after-reply mention judge (never blocks a reply)
# The judge embeds as background work, so the sidecar answers "busy" at once
# while anything else embeds (live 2026-12-12: 7/8 judge requests). Retry after
# these pauses (the last one repeats), all inside the same JUDGE_WAIT_S budget.
JUDGE_BUSY_PAUSE_S = (0.5, 1.0, 2.0)
# Measured 2026-12-12: best line by mean Japanese/translation cosine.
# 66/70 correct, with one false "told".
SAID_MIN = 0.58
# One line only (the translation is missing, or it is the same text because
# the display language is Japanese): scored alone against its own measured
# threshold (same 70-pair set, _context/RESULTS.md part 2): Japanese line
# alone best at 0.46 (60/70), translation alone best at 0.69 (62/70). Not
# re-measured on a live sidecar in fix round 8 (the measured values are used).
SAID_MIN_SINGLE = 0.46
SAID_MIN_TRANSLATION_ONLY = 0.69

SOURCE = "meaning"
NONE = "none"
SELF_OPTIONS = ("self", "vital", NONE)

_ENGINES = {}
_NOTE_LINES = re.compile(r"\s*\n\s*|(?<=[.!?])\s+|(?<=[。！？])\s*")


class Verdicts(list):
    """reply_mentions_many's answers (one per note) plus `reason`, why the
    baseline could not judge: None, or meaning.request_vectors' reason
    ("off", "down", "loading", "busy", "timeout", "invalid")."""
    reason = None


@dataclass(frozen=True)
class Judgement:
    """One answer. For the meaning baseline, `confidence` is the deciding
    example cosine clipped to 0-1 (how close to a measured example), not a
    calibrated probability."""
    value: object
    confidence: float
    source: str = SOURCE


def value_of(result):
    """The answer's value, or None when nothing could judge."""
    return None if result is None else result.value


def _confidence(score):
    try:
        return max(0.0, min(1.0, float(score)))
    except (TypeError, ValueError):
        return 0.0


def available():
    """Whether a decision engine can be tried now."""
    return ENGINE in _ENGINES or meaning.self_ready()


def _try_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception:
        return None


def _valid(result, kind, options):
    if not isinstance(result, Judgement):
        return False
    if kind == "bool":
        return isinstance(result.value, bool)
    return result.value in options


def _preferred(question_id, kind, state, options=()):
    engine = _ENGINES.get(ENGINE)
    if engine is None or state is None:
        return None
    result = _try_call(engine, question_id, kind, state, tuple(options))
    return result if _valid(result, kind, options) else None


def _decide(question_id, kind, state, options, baseline, *args, **kwargs):
    result = _preferred(question_id, kind, state, options)
    return _try_call(baseline, *args, **kwargs) if result is None else result


def _vector(text, vector):
    # Chat has already tried recall and the bounded foreground embedder slot.
    return meaning.cached_vector(text) if vector is None else vector


def _meaning_ask(text, vector):
    vector = _vector(text, vector)
    if vector is None:
        return None
    kind = meaning.awareness_kind(text, vector=vector)
    scores = meaning.awareness_scores(text, vector=vector)
    if scores is None:
        return None if kind is None else Judgement(kind, 0.0)
    own, vital, other = scores
    decisive = own if kind == "self" else vital if kind == "vital" else other
    return Judgement(kind or NONE, _confidence(decisive))


def asks_about_self(text, vector=None):
    """Judgement with value 'self', 'vital' or 'none'; None when it cannot judge."""
    return _decide("asks_about_self", "choice", text, SELF_OPTIONS, _meaning_ask, text, vector)


def _capability_options():
    return (*meaning.CAPABILITY_REQUESTS, NONE)


def _meaning_capability(text, vector):
    vector = _vector(text, vector)
    if vector is None:
        return None
    key = meaning.capability_request(text, vector=vector)
    match = meaning.capability_match(text, vector=vector)
    if match is None:
        return None if key is None else Judgement(key, 0.0)
    score = match[1] or 0.0
    return Judgement(key or NONE, _confidence(score if key else 1.0 - score))


def capability_request(text, vector=None):
    """Judgement with the requested capability key or 'none'."""
    return _decide("capability_request", "choice", text, _capability_options(),
                   _meaning_capability, text, vector)


def _meaning_sensitive(text_or_vector, *, vector):
    data = _vector(text_or_vector, vector) if isinstance(text_or_vector, str) else text_or_vector
    answer = moment_recall.sensitive_vector(data)
    if not isinstance(answer, bool):
        return None
    scores = _try_call(meaning.example_scores, data, meaning.SENSITIVE_MOMENT, meaning.CHAT)
    if not scores:
        return Judgement(answer, 0.0)
    return Judgement(answer, _confidence(scores[0] if answer else scores[1]))


def is_sensitive(text_or_vector, *, vector=None):
    """Judgement whether the turn should hold ordinary announcements."""
    state = text_or_vector if isinstance(text_or_vector, str) else None
    return _decide("is_sensitive", "bool", state, (), _meaning_sensitive,
                   text_or_vector, vector=vector)


def _note_lines(note):
    texts = (note,) if isinstance(note, str) else note if isinstance(note, (list, tuple)) else ()
    return tuple(line.strip() for text in texts if isinstance(text, str)
                 for line in _NOTE_LINES.split(text) if line.strip())


def _reply_lines(reply_jp, reply_translation):
    """(lines, threshold): both lines with SAID_MIN, or the one distinct line
    with its single-language threshold (Japanese display: the two are the
    same text; a missing translation; a missing Japanese line)."""
    jp, tr = (line.strip() if isinstance(line, str) else "" for line in (reply_jp, reply_translation))
    if jp and tr and jp != tr:
        return [jp, tr], SAID_MIN
    if jp:
        return [jp], SAID_MIN_SINGLE
    return ([tr], SAID_MIN_TRANSLATION_ONLY) if tr else ([], SAID_MIN)


def _meaning_mentions(notes, reply_jp, reply_translation, timeout=JUDGE_WAIT_S):
    """One Judgement per note, or (None, reason) when the embedder could not
    answer within `timeout`."""
    lines, least = _reply_lines(reply_jp, reply_translation)
    flat = [line for note in notes for line in note]
    deadline = time.monotonic() + timeout
    attempt = 0
    while True:
        scores, reason = meaning.response_similarities(
            lines, flat, timeout=max(0.0, deadline - time.monotonic()))
        if reason not in ("busy", "loading"):
            break  # an answer, or "off"/"down"/"timeout"/"invalid": no retry
        pause = JUDGE_BUSY_PAUSE_S[min(attempt, len(JUDGE_BUSY_PAUSE_S) - 1)]
        attempt += 1
        if deadline - time.monotonic() <= pause:
            return None, reason  # the shared budget would run out
        time.sleep(pause)
    if scores is None or len(scores) != sum(map(len, notes)):
        return None, reason or "invalid"
    scores = iter(scores)
    best = [max(islice(scores, len(note))) for note in notes]
    return [Judgement(score >= least, _confidence(score)) for score in best], None


def reply_mentions_many(notes, reply_jp, reply_translation, *, timeout=JUDGE_WAIT_S):
    """Judge each note separately with the baseline embedder (note-line
    vectors are cached), waiting at most `timeout` seconds. Returns Verdicts:
    one Judgement (value True/False) or None (unknown) per note, and
    `.reason` when the baseline could not answer."""
    notes = [_note_lines(note) for note in notes]
    answers = Verdicts(_preferred("reply_mentions", "bool",
                                  {"note": note, "reply": (reply_jp, reply_translation)})
                       if note else None for note in notes)
    missing = [index for index, answer in enumerate(answers) if answer is None and notes[index]]
    if missing:
        fallback = _try_call(_meaning_mentions, [notes[index] for index in missing],
                             reply_jp, reply_translation, timeout)
        judged, reason = fallback if isinstance(fallback, tuple) else (None, "invalid")
        if judged is None:
            answers.reason = reason
        else:
            for index, answer in zip(missing, judged):
                answers[index] = answer
    return answers


def reply_mentions(note_lines, reply_jp, reply_translation):
    """Judgement whether any note line meets the threshold across the reply."""
    answer, = reply_mentions_many([note_lines], reply_jp, reply_translation)
    return answer
