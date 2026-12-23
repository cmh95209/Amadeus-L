"""File recall checked by the decision model (the File recall check setting).

The embedder shortlists the files a message may be about; the decision
model (decision_engine.py) then picks one of them or "none". Without it the
best-scoring file won whenever it cleared a number, so an unrelated document
kept coming back during goodnight talk (MH 2026-12-16). Measured on MH's
history (decision-lab recall-eval, Phase 1): unrelated recalls 111 -> 17,
right ones 14 -> 21, about 1.1 calls per message.

One judgement per turn (decide), read by three places:
- attachments._by_meaning: word-rule matches of this chat are kept only when
  the judge does not say "none" (VERIFY_P) - this replaces the embedder's
  misfit and "other media" checks; with no word match, the file of this chat
  the judge picked;
- cross_files.pick: the file of another chat the judge picked (her note line,
  or the file when they ask her to look again), or a memory hint (HINT_P);
- attachments._follow_up: is the newest message still about the file
  recalled before (FOLLOW_P)?
Every call returns None when there is no judgement (the judge is off, not
ready, slow or failing): the caller then runs exactly its old code. Message
text is never logged (decision_engine logs option keys and numbers only).
"""
from __future__ import annotations

import re
import threading
import time
from datetime import datetime, timedelta

import action_lines
import decision_engine
import recall_activity
import meaning
import memory as store

# ---- TUNABLES ----------------------------------------------------------------
ENABLED = True              # False = the embedder alone (today's recall)
SHORTLIST_K = 4
SHORTLIST_MIN = 0.30        # embedder fit to enter the shortlist (message alone or with the messages before)
IN_CHAT_DAYS = 30           # files of this chat considered (the embedder alone: 48 h)
IN_CHAT_MAX = 2000          # the newest of them, at most (keep below meaning.DESC_KEEP)
PREPARE_NOW_MAX = 2         # file descriptions still missing: this few are prepared while the reply waits,
PREPARE_MIN_S = 0.7         # one by one after the searches, while this much time is left (one takes about 0.6 s)
PICK_P = 0.60               # judge probability to accept a file
LOOK_P = 0.60               # "look at it again now" -> the real file
VERIFY_P = 0.50             # a word-rule match is kept when the judge does not say "none" this strongly
FOLLOW_P = 0.50             # follow-up: still about the recalled file
HINT_P = 0.70               # a memory hint from another chat
HINT_MIN = None             # shortlist fit a hint needs; None = cross_files.HINT_MIN
OFF_TOPIC_LIMIT = None      # follow-ups let go after this many; None = meaning.RECALL_OFF_TOPIC_LIMIT
CONTEXT_MESSAGES = 2        # the user's messages before, in the state (cross_files.CONTEXT_MESSAGES)
BEFORE_CHARS = 400          # each of them, at most
REPLY_CHARS = 300           # her last reply, at most
NEWEST_CHARS = 600          # the newest message, at most
LABEL_CHARS = 300           # a file's description in its option
HISTORY_ROWS = 200          # messages read back for the state
DECISIONS_KEPT = 16         # turns remembered (one turn asks from several places)
TURN_BUDGET_CARD_S = 1.5    # the judge's time in one turn, at most (graphics card); then today's path
TURN_BUDGET_PROCESSOR_S = 6.0   # the same with the judge on the processor
JUDGE_RESERVE_CARD_S = 0.35
JUDGE_RESERVE_PROCESSOR_S = 1.0
QUERY_CHARS = 224           # a cold semantic search, never the reply or the judge's state
CONTEXT_CHARS = 160         # contextual search, newest message gets at least half
CONTEXT_MIN_S = 0.15        # avoid starting work with almost no time left
DIRECT_FIT = 0.55
DIRECT_MARGIN = 0.10
WAIT_SLACK_S = 0.2          # a second asker of the same turn waits this much past the budget

Q_PICK = ("Which earlier shared file is the user's newest message about? Answer 'none' unless the newest "
          "message refers to one of these files: asks about it, mentions what is in it, or keeps talking "
          "about it. Sharing a topic or a mood is not enough.")
Q_LOOK = ("Does the user's newest message ask Amadeus to look at, read, watch or check an earlier shared "
          "file again right now?")
Q_FOLLOW = "Is the user's newest message still about this earlier shared file? {f}"
Q_HINT = ("Would it feel natural for Amadeus to be reminded of this earlier shared file because of what the "
          "user is talking about right now? {f}")
NOT_READY = "descriptions not ready"     # the log's reason
NONE_ONE = "not about this file"
NONE_MANY = "The newest message is not about any of these files"
KINDS = ("picture", "document", "video")
# ------------------------------------------------------------------------------

_decisions = {}             # (chat, newest message, its text) -> the turn's judgement (None = none)
_inflight = {}              # the same key -> (Event, _Budget) while one asker works it out
_lock = threading.Lock()    # held for the dict lookups and stores only, never for the work
_local = threading.local()


def reset() -> None:
    with _lock:
        _decisions.clear()


def words_pass() -> bool:
    """True while decide() reads the word rules alone (no embedder checks)."""
    return getattr(_local, "words", False)


# ---- what the judge reads ----------------------------------------------------

def _history(conv, newest_id):
    """(the newest message's text or None, the user's messages before it,
    her last reply before it) - read from the chat."""
    conn = store._connect_db()
    try:
        c = conn.cursor()
        store._ensure_messages_table(c)
        sql = "SELECT id, role, content, touch, active FROM messages WHERE conversation_id = ?"
        args = [int(conv)]
        if newest_id:
            sql += " AND id <= ?"
            args.append(int(newest_id))
        rows = c.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, HISTORY_ROWS)).fetchall()
    finally:
        conn.close()
    newest, users, reply = None, [], ""
    for mid, role, content, touch, active in reversed(rows):
        if newest_id and mid == int(newest_id):
            newest = action_lines.without_notes(content or "")
        elif role == "user" and touch is None:
            text = action_lines.without_notes(content or "")
            users.append(re.sub(r"\[[^\]]*\]", " ", text).strip())   # labels are not their words
        elif role == "assistant" and active != 0:
            reply = (content or "")[:REPLY_CHARS]
    return newest, users[-CONTEXT_MESSAGES:], reply


def state_text(turn) -> str:
    lines = [f"User: {u[:BEFORE_CHARS]}" for u in turn["before"]]
    if turn.get("reply"):
        lines.append(f"Amadeus: {turn['reply'][:REPLY_CHARS]}")
    lines.append(f"User (newest message): {turn['text'][:NEWEST_CHARS]}")
    return "\n".join(lines)


def file_label(row, conv) -> str:
    import attachments
    kind = {"picture": "Picture", "document": "Document", "video": "Video"}.get(row.get("kind"), "File")
    desc = attachments.describe(row)[:LABEL_CHARS]
    where = ("sent in this chat" if int(row["conversation_id"]) == int(conv)
             else "sent in another chat")
    return f"{kind} {where} on {str(row.get('created_at'))[:10]}: {desc}"


def _excerpt(text, limit):
    """Keep both the initial subject and a trailing request."""
    if len(text) <= limit:
        return text
    head = limit // 3
    return text[:head] + " " + text[-(limit - head - 1):]


def _context_query(turn):
    before = [t.strip() for t in turn["before"] if t.strip()][-CONTEXT_MESSAGES:]
    if not before:
        return ""
    newest = _excerpt(turn["text"].strip(), CONTEXT_CHARS // 2)
    each = (CONTEXT_CHARS - len(newest)) // len(before) - 1
    return " ".join([t[-each:] for t in before] + [newest])


def _search_scores(query, descs, budget, stage):
    if budget is None:
        return meaning.fits(query, descs)
    left = budget.prep_left()
    if left <= 0 or (stage == "context" and left < CONTEXT_MIN_S):
        return None
    if not meaning.prime_queries([query], left, turn=budget.turn, stage=stage):
        return None
    # Never retry an evicted vector or wait for file descriptions here: the
    # ones not ready are queued and come back as None.
    return meaning.fits(query, descs, block=False, cached_only=True, partial=True)


def _prepare_missing(descs, searches, budget) -> None:
    """With the time the searches left over, prepare one or two file
    descriptions still missing (newest first) and fill in their scores.
    `searches` = [(query, its scores)]; the scores are changed in place.
    budget.unready = how many could not be compared."""
    def unready():
        return list(dict.fromkeys(d for i, d in enumerate(descs) if any(s[i] is None for _, s in searches)))
    missing = unready()
    if budget and 0 < len(missing) <= PREPARE_NOW_MAX:
        for desc in reversed(missing):
            left = budget.prep_left()
            if meaning.missing_descriptions([desc]) and (
                    left < PREPARE_MIN_S or not meaning.prepare_now([desc], left)):
                break
            for query, scores in searches:
                got = meaning.fits(query, [desc], block=False, cached_only=True, partial=True)
                if got and got[0] is not None:
                    scores[:] = [got[0] if d == desc else s for d, s in zip(descs, scores)]
        missing = unready()
    if budget:
        budget.unready = len(missing)


def shortlist(turn, conv, newest_id, now, budget=None) -> list | None:
    """[(row, fit)]: the files of this chat (IN_CHAT_DAYS) and of other chats
    (cross_files, while cross-chat search is on) the message fits best.
    budget.unready = how many descriptions could not be compared yet."""
    import attachments
    import cross_files
    import cross_tab
    since = (now - timedelta(days=IN_CHAT_DAYS)).strftime("%Y-%m-%d")
    rows = list(store.attachments_where(
        "conversation_id = ? AND message_id IS NOT NULL AND message_id != ? AND created_at >= ?",
        (int(conv), int(newest_id), since)))[-IN_CHAT_MAX:]
    if cross_files.ENABLED and cross_tab.search_on():
        rows += cross_files._candidates(conv, now)
    if not rows:
        return []
    descs = [attachments.describe(r) for r in rows]
    newest = turn["text"].strip()
    query = newest if meaning.cached_vector(newest) is not None else _excerpt(newest, QUERY_CHARS)
    a = _search_scores(query, descs, budget, "latest")
    if a is None:
        if budget:
            # (nothing was compared, so no file description is to blame)
            recall_activity.record(newest_id, "shortlist", 0,
                                   reason="budget" if budget.prep_left() <= 0 else "embedder",
                                   prep=budget.total - budget.left())
        return None
    b = [0.0] * len(rows)
    searches = [(query, a)]
    best, runner = sorted([s or 0.0 for s in a] + [0.0], reverse=True)[:2]
    if len(newest) <= CONTEXT_CHARS // 2 or best < DIRECT_FIT or best - runner < DIRECT_MARGIN:
        joined = _context_query(turn)
        if joined:
            contextual = _search_scores(joined, descs, budget, "context")
            if contextual is not None:
                b = contextual
                searches.append((joined, b))
            elif best < SHORTLIST_MIN:
                if budget:
                    recall_activity.record(newest_id, "shortlist", 0,
                                           reason="budget" if budget.prep_left() < CONTEXT_MIN_S else "embedder",
                                           prep=budget.total - budget.left(),
                                           unready=sum(s is None for s in a))
                return None  # incomplete search cannot establish a confident "none"
    _prepare_missing(descs, searches, budget)
    scored = sorted(((max(x or 0.0, y or 0.0), i) for i, (x, y) in enumerate(zip(a, b))), reverse=True)
    return [(rows[i], s) for s, i in scored[:SHORTLIST_K] if s >= SHORTLIST_MIN]


def _word_rules(text, conv, newest_id, now) -> dict:
    """{kind: rows} of the app's explicit rules only (numbers, "the last
    photo", words next to "photo"), without the embedder's checks."""
    import attachments
    _local.words = True
    try:
        return {"picture": attachments.referenced(text, conv, newest_id, now),
                "document": attachments.referenced_documents(text, conv, newest_id, now),
                "video": attachments.referenced_videos(text, conv, newest_id, now)}
    finally:
        _local.words = False


def _mode(row, conv, look_p) -> str:
    import cross_files
    other = int(row["conversation_id"]) != int(conv)
    if look_p >= LOOK_P and row.get("kind") in ("picture", "document") and (
            row.get("kind") == "picture" or int(row.get("tokens") or 0) <= cross_files.FILE_DOC_MAX_TOKENS):
        return "file"
    return "note" if other else "again"


def _other_chat_row(row) -> dict:
    import cross_files
    row = dict(row)
    row["_other_chat"] = True
    row["_note"] = cross_files.FILE_NOTE.format(title=cross_files._title(row.get("conversation_id")),
                                                day=cross_files._day(row))
    return row


# ---- the turn's judgement ----------------------------------------------------

def decide(conv, newest_id, text, now=None):
    """The judgement for this turn (asked once, then remembered), or None
    (also when nothing fits but some files could not be compared yet):
    {"kind": "words", "kept": {kind: rows}} | {"kind": "own"} |
    {"kind": "pick", "row", "other", "mode", "p"} | {"kind": "hint", "row"} |
    {"kind": "none"}; each with the "state" it was asked about (and the
    turn's "budget"). One asker works a turn out; another asker of the same
    turn waits for it (within the turn's budget), askers of other turns never
    wait. No judgement (a failure, the budget spent) is remembered too."""
    try:
        if not ENABLED or conv is None or newest_id is None:
            return None
        if not _known_turn(int(conv), int(newest_id)) and not decision_engine.available():
            return None                # (no chat read while the judge is off)
        newest, before, reply = _history(conv, newest_id)
        turn = {"text": newest if newest is not None else (text or ""), "before": before, "reply": reply}
        if not turn["text"].strip():
            return None
        key = (int(conv), int(newest_id), turn["text"])
        ready = decision_engine.available()
        fresh = (threading.Event(), _Budget())
        with _lock:
            # A turn already decided stays decided, even if the judge stopped since.
            if key in _decisions:
                return _decisions[key]
            work = _inflight.get(key)
            mine = work is None
            if mine:
                if not ready:
                    return None
                work = _inflight[key] = fresh
        done, budget = work
        budget.turn = newest_id
        if not mine:
            done.wait(max(0.0, budget.left()) + WAIT_SLACK_S)
            with _lock:
                return _decisions.get(key)
        verdict = None
        budget.begin()
        try:
            verdict = _decide(turn, int(conv), int(newest_id), now or datetime.now(), budget)
            if verdict is not None:
                verdict["budget"] = budget
        except Exception as exc:
            print("[Amadeus] Recall judge skipped:", type(exc).__name__)
        finally:
            budget.end()
            with _lock:
                _decisions[key] = verdict
                while len(_decisions) > DECISIONS_KEPT:
                    _decisions.pop(next(iter(_decisions)))
                _inflight.pop(key, None)
            done.set()
        return verdict
    except Exception as exc:
        print("[Amadeus] Recall judge skipped:", type(exc).__name__)
        return None


def _known_turn(conv, newest_id) -> bool:
    """This turn is decided or being decided (whatever its text)."""
    with _lock:
        return any(k[:2] == (conv, newest_id) for k in (*_decisions, *_inflight))


class _Budget:
    """The judge's time in one turn (decide() and the follow-up share it).
    Once it is spent the turn has no judgement: today's path."""

    def __init__(self):
        try:
            dev = decision_engine.decision_server.device()
        except Exception:
            dev = ""
        self.total = TURN_BUDGET_CARD_S if dev == "card" else TURN_BUDGET_PROCESSOR_S
        reserve = JUDGE_RESERVE_CARD_S if dev == "card" else JUDGE_RESERVE_PROCESSOR_S
        self.reserve = min(reserve, self.total / 4)
        self.turn = 0
        self.unready = 0               # file descriptions the shortlist could not compare
        self.spent = 0.0
        self._since = None

    def prep_left(self):
        return self.left() - self.reserve

    def begin(self) -> None:
        self._since = time.monotonic()

    def end(self) -> None:
        if self._since is not None:
            self.spent += time.monotonic() - self._since
            self._since = None

    def left(self) -> float:
        running = time.monotonic() - self._since if self._since is not None else 0.0
        return self.total - self.spent - running


def _ask(state, questions, budget):
    """decision_engine.ask within the turn's budget: each call's timeout is
    the smaller of the engine's and the time left; None once it is spent."""
    if budget is None:
        return decision_engine.ask(state, questions)
    left = budget.left()
    start = time.monotonic()
    a = decision_engine.ask(state, questions, min(decision_engine._timeout(), left)) if left > 0 else None
    reason = ""
    if budget.left() <= 0 or left <= 0:
        reason = "budget"
        a = None
    elif a is None:
        reason = decision_engine.last_failure()
    outcome = next(iter(questions))
    if a and "pick" in a:
        probs = a["pick"]["probabilities"]
        key = max(probs, key=probs.get)
        outcome = key if probs[key] >= PICK_P else "none"
        if outcome == "none" and budget.unready:
            reason = NOT_READY         # the right file may be one of those
    candidate, fit = None, None
    if hasattr(budget, "short") and budget.short:
        index = int(outcome.split("_")[1]) - 1 if outcome.startswith("file_") else 0
        row, fit = budget.short[index]
        candidate = row.get("id")
    recall_activity.record(budget.turn, outcome, time.monotonic() - start, reason=reason,
                           candidate=candidate, fit=fit, prep=budget.total - left,
                           unready=budget.unready)
    return a


def _decide(turn, conv, newest_id, now, budget=None):
    import attachments
    import cross_files
    state = state_text(turn)
    words = _word_rules(turn["text"], conv, newest_id, now)
    if any(words.values()):
        # Every word-rule match is checked in one call: one question each,
        # worded as when it was asked alone.
        matches = [(kind, r) for kind in KINDS for r in words[kind]]
        a = _ask(state, {f"verify_{i + 1}": {
            "type": "choice", "instructions": Q_PICK,
            "criteria": {"file_1": file_label(r, conv), "none": NONE_ONE}}
            for i, (_, r) in enumerate(matches)}, budget)
        if a is None:
            return None
        kept = {k: [] for k in KINDS}
        for i, (kind, r) in enumerate(matches):
            p_none = a[f"verify_{i + 1}"]["probabilities"].get("none", 0)
            if p_none < VERIFY_P:
                kept[kind].append(r)
            else:
                attachments._log_recall(r, f"dropped - not about this file (recall judge, none p={p_none:.2f})")
        return {"kind": "words", "kept": kept, "state": state}
    own = store.attachments_where("message_id = ?", (int(newest_id),)) if newest_id else []
    if own:                            # the message brings files of its own
        return {"kind": "own", "state": state}
    short = shortlist(turn, conv, newest_id, now, budget)
    if short is None:
        return None
    if short:
        if budget:
            budget.short = short
        crit = {f"file_{i + 1}": file_label(r, conv) for i, (r, _) in enumerate(short)}
        crit["none"] = NONE_MANY
        a = _ask(state, {"pick": {"type": "choice", "instructions": Q_PICK, "criteria": crit},
                         "look": {"type": "noul", "instructions": Q_LOOK}}, budget)
        if a is None:
            return None
        probs = a["pick"]["probabilities"]
        key = max(probs, key=probs.get)
        if key != "none" and probs[key] >= PICK_P:
            row = short[int(key.split("_")[1]) - 1][0]
            other = int(row["conversation_id"]) != conv
            mode = _mode(row, conv, a["look"]["noul"])
            row = _other_chat_row(row) if other else dict(row)
            attachments._log_recall(row, (f"from another chat ({mode}, " if other else
                                          "the message is about this file (") + f"recall judge p={probs[key]:.2f})")
            return {"kind": "pick", "row": row, "other": other, "mode": mode, "p": float(probs[key]),
                    "state": state}
        if budget and budget.unready:
            return None                # "none" of the ready files only
        top, fit = short[0]
        hint_min = cross_files.HINT_MIN if HINT_MIN is None else HINT_MIN
        if (cross_files.HINTS and int(top["conversation_id"]) != conv and fit >= hint_min
                and top["id"] not in cross_files._hinted.get(conv, ())):
            h = _ask(state, {"hint": {"type": "noul",
                                      "instructions": Q_HINT.format(f=file_label(top, conv))}}, budget)
            if h is None:
                return None
            if h["hint"]["noul"] >= HINT_P:
                cross_files._hinted.setdefault(conv, set()).add(top["id"])
                while len(cross_files._hinted) > 64:
                    cross_files._hinted.pop(next(iter(cross_files._hinted)))
                row = _other_chat_row(top)
                attachments._log_recall(row, f"memory hint from another chat (recall judge p={h['hint']['noul']:.2f})")
                return {"kind": "hint", "row": row, "state": state}
    elif budget and budget.unready:
        recall_activity.record(newest_id, "shortlist", 0, reason=NOT_READY,
                               prep=budget.total - budget.left(), unready=budget.unready)
        return None
    return {"kind": "none", "state": state}


# ---- the places that ask -----------------------------------------------------

def in_chat(text, picked, kind, conv, newest_id, now=None):
    """attachments._by_meaning: the files of this chat of `kind` the message
    is about ([] = none), or None (no judgement: the old code decides)."""
    if words_pass():
        return list(picked)            # the word rules alone
    d = decide(conv, newest_id, text, now)
    if d is None:
        return None
    if d["kind"] == "words":
        return [dict(r) for r in d["kept"].get(kind, [])]
    if d["kind"] == "pick" and not d["other"] and d["row"].get("kind", "picture") == kind:
        return [dict(d["row"])]
    return []


def other_chat(text, conv, newest_id, now=None):
    """cross_files.pick: (row, "note" | "file" | "hint") or (None, None), or
    None (no judgement: the old code decides)."""
    d = decide(conv, newest_id, text, now)
    if d is None:
        return None
    if d["kind"] == "pick" and d["other"]:
        return dict(d["row"]), d["mode"]
    if d["kind"] == "hint":
        return dict(d["row"]), "hint"
    return None, None


def follow_up(conv, newest_id, text, last):
    """attachments._follow_up, for the file recalled before (`last`, its
    entry in attachments._recalled_last): (row, "note" | "file") or
    (None, None), or None (no judgement: the old code decides)."""
    d = decide(conv, newest_id, text)
    if d is None:
        return None
    if d["kind"] != "none":
        return None, None              # this turn already recalled (or showed) something else
    row = dict(last["row"])
    budget = d.get("budget")           # the same turn budget as the judgement
    if budget is not None:
        budget.begin()
    try:
        a = _ask(d["state"], {
            "follow": {"type": "noul", "instructions": Q_FOLLOW.format(f=file_label(row, conv))},
            "look": {"type": "noul", "instructions": Q_LOOK}}, budget)
    finally:
        if budget is not None:
            budget.end()
    if a is None:
        return None
    import attachments
    if a["follow"]["noul"] >= FOLLOW_P:
        mode = "file" if _mode(row, conv, a["look"]["noul"]) == "file" else "note"
        last["off_topic"] = 0                      # still about it: it stays
        last["firm"] = True
        last["used_for"], last["mode"] = newest_id, mode
        attachments._log_recall(row, f"follow-up on the file recalled before ({mode}, recall judge)")
        return row, mode
    last["off_topic"] = last.get("off_topic", 0) + 1
    limit = meaning.RECALL_OFF_TOPIC_LIMIT if OFF_TOPIC_LIMIT is None else OFF_TOPIC_LIMIT
    if last["off_topic"] >= limit:
        attachments._recalled_last.pop(conv, None)     # the talk has moved on
    return None, None
