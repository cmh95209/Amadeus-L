"""Client for the decision model (decision_server.py runs it).

The decision model answers typed questions about a short state text with
probabilities: `choice` (pick one option), `noul` (yes/no, the probability
of yes) and `score` (a level). One request can carry several questions.

It never raises. Every call returns None when the judge is off, not ready,
failing, too slow (the timeout follows the device: about 0.5 s on the card,
4 s on the processor) or gives a malformed answer - and the caller then
runs exactly its old path (today: the embedder alone).

The log line names only option keys and probabilities, never message text,
so callers use short ids as option keys (e.g. "file_1") and put the words
in the option descriptions.
"""
from __future__ import annotations

import json
import socket
import threading
import urllib.error
import urllib.request
from collections import OrderedDict

import decision_server

# ---- TUNABLES ----------------------------------------------------------------
TIMEOUT_CARD_S = 0.5        # one call with the judge on the graphics card
TIMEOUT_PROCESSOR_S = 5.8   # one call with the judge on the processor
CACHE_SIZE = 64             # answers kept, keyed on (state, questions)
LOG_DECISIONS = True        # one app-log line per call (no message text)
LOG_NAME = "Recall judge"   # the log line's name
MAX_STATE_CHARS = 4000      # longer states keep their end (the newest message)
NONE_KEY = "none"           # choose(): the key of the "none of these" option
TYPES = ("choice", "noul", "score")
# ------------------------------------------------------------------------------

_cache: OrderedDict = OrderedDict()
_cache_lock = threading.Lock()
_result = threading.local()


def last_failure():
    return getattr(_result, "reason", "error")


def available() -> bool:
    """The judge is ready to answer."""
    try:
        return decision_server.url() is not None
    except Exception:
        return False


def _timeout() -> float:
    try:
        dev = decision_server.device()
    except Exception:
        dev = ""
    return TIMEOUT_CARD_S if dev == "card" else TIMEOUT_PROCESSOR_S


def _log(text: str, log_as: str) -> None:
    if LOG_DECISIONS:
        print(f"[Amadeus] {log_as}: {text}", flush=True)


def _summary(answers: dict) -> str:
    """Keys and numbers only."""
    parts = []
    for qid, a in answers.items():
        kind = a.get("type") or ("noul" if "noul" in a else "choice" if "choice" in a else "score")
        if kind == "choice":
            p = a["probabilities"].get(a["choice"], 0.0)
            parts.append(f"{a['choice']} p={p:.2f}")
        elif kind == "noul":
            parts.append(f"{qid} p={float(a['noul']):.2f}")
        else:
            parts.append(f"{qid} score={float(a.get('score', 0.0)):.2f}")
    return ", ".join(parts)


def _valid_questions(questions: dict) -> bool:
    if not isinstance(questions, dict) or not questions:
        return False
    for qid, q in questions.items():
        if not isinstance(qid, str) or not isinstance(q, dict) or q.get("type") not in TYPES:
            return False
        if q["type"] == "choice" and not (isinstance(q.get("criteria"), dict) and q["criteria"]):
            return False
        if q["type"] == "score" and not (isinstance(q.get("criteria"), list)
                                         and len(q["criteria"]) >= 2):
            return False
    return True


def _num(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _valid_answers(answers, questions: dict) -> bool:
    if not isinstance(answers, dict):
        return False
    for qid, q in questions.items():
        a = answers.get(qid)
        if not isinstance(a, dict):
            return False
        if q["type"] == "choice":
            probs = a.get("probabilities")
            if (not isinstance(probs, dict) or not probs
                    or not all(_num(v) for v in probs.values())
                    or not probs.keys() <= q["criteria"].keys()
                    or a.get("choice") not in probs):
                return False
        elif q["type"] == "noul":
            if not _num(a.get("noul")):
                return False
        elif not _num(a.get("score")):
            return False
    return True


def ask(state, questions, timeout: float | None = None, *, log_as: str = LOG_NAME):
    """Ask several questions about one state in one call.

    questions: {id: {"type": "choice"|"noul"|"score", "instructions": ...,
    "criteria": ...}} -> the answers {id: answer} as the server gives them;
    or a list of such questions -> a list of answers in the same order.
    None when off, not ready, slow, failing or malformed."""
    _result.reason = "error"
    try:
        as_list = isinstance(questions, list)
        qs = ({f"q{i}": q for i, q in enumerate(questions)} if as_list
              else questions)
        if not _valid_questions(qs):
            _log("skipped (error)", log_as)
            return None
        # Turning the model off also disables previously cached judgments.
        base = decision_server.url()
        if base is None:
            _result.reason = "unavailable"
            if decision_server.state() in ("loading", "failed"):
                _log("skipped (not ready)", log_as)
            return None
        text = state if isinstance(state, str) else json.dumps(state, ensure_ascii=False)
        text = text[-MAX_STATE_CHARS:]
        key = (text, json.dumps(qs, sort_keys=True, ensure_ascii=False))
        with _cache_lock:
            hit = _cache.get(key)
            if hit is not None:
                _cache.move_to_end(key)
        if hit is None:
            hit = _post(base, text, qs, _timeout() if timeout is None else timeout, log_as)
            if hit is None:
                return None
            with _cache_lock:
                _cache[key] = hit
                while len(_cache) > CACHE_SIZE:
                    _cache.popitem(last=False)
            _log(_summary(hit), log_as)
        answers = json.loads(json.dumps(hit))   # callers get their own copy
        return [answers[f"q{i}"] for i in range(len(qs))] if as_list else answers
    except Exception:
        try:
            _log("skipped (error)", log_as)
        except Exception:
            pass
        return None


def _post(base: str, text: str, qs: dict, timeout: float, log_as: str):
    body = json.dumps({"state": text, "questions": qs}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(base + "/v1/systemone", data=body,
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as exc:
        with exc:
            detail = exc.read(4096).lower()
        if b"physical batch" in detail or b"too large" in detail or b"context size" in detail:
            _result.reason = "input"
        _log("skipped (error)", log_as)
        return None
    except (socket.timeout, TimeoutError):
        _result.reason = "timeout"
        _log("skipped (timeout)", log_as)
        return None
    except urllib.error.URLError as e:
        if isinstance(e.reason, (socket.timeout, TimeoutError)):
            _result.reason = "timeout"
            _log("skipped (timeout)", log_as)
        else:
            _log("skipped (error)", log_as)
        return None
    except Exception:
        _log("skipped (error)", log_as)
        return None
    answers = data.get("answers") if isinstance(data, dict) else None
    if not _valid_answers(answers, qs):
        _log("skipped (error)", log_as)
        return None
    return {qid: answers[qid] for qid in qs}


def choose(state, options: dict, none_option: str | None = None, timeout: float | None = None,
           *, instructions: str = "Which option fits best?", log_as: str = LOG_NAME):
    """Pick one of `options` ({key: description}); none_option = the
    description of an extra "none of these" option (key NONE_KEY), or None
    for no such option. -> (key, probability) of the top option, or None."""
    try:
        criteria = dict(options or {})
        if none_option is not None:
            criteria[NONE_KEY] = none_option
        answers = ask(state, {"pick": {"type": "choice", "instructions": instructions,
                                       "criteria": criteria}}, timeout, log_as=log_as)
        if answers is None:
            return None
        probs = answers["pick"]["probabilities"]
        top = max(probs, key=probs.get)
        return top, float(probs[top])
    except Exception:
        return None


def yes_no(state, question: str, timeout: float | None = None, *, log_as: str = LOG_NAME):
    """The probability that the answer to `question` is yes, or None."""
    try:
        answers = ask(state, {"yes": {"type": "noul", "instructions": question}}, timeout,
                      log_as=log_as)
        return None if answers is None else float(answers["yes"]["noul"])
    except Exception:
        return None


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()
