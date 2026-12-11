"""Other-tab catch-up and transcript recall across all chats.

Two independent features, each with its own switch in Settings -> Preferences
(both ON by default; data/cross_tab.json):

1. CATCH-UP ("Remember my other chats") - catch_up_block():
   a short note on the user's other tabs, newest first, filled up to a token
   budget: the newest FULL_TABS tabs get their rolling summary + last lines,
   older ones a one-line mention. No day or tab limit - the budget decides.
   It changes only when another tab changes (dates, not "2 hours ago"), so it
   sits with her fixed blocks and keeps the prompt-cache discount.

2. SEARCH ("Search old chats") - ReplySearch:
   language-agnostic keyword and semantic ranking across all chats. Messages
   already in the reply are masked. One scene can go in its changing note.

Plus LEARN ON LEAVE (always on): when the user leaves a tab with enough new
messages, the memory service learns from it at once instead of waiting for
its usual 10 messages (cm_bridge.learn_now).

Every number worth tuning is in the TUNABLES block below. Neither feature
ever writes to the chat database; both fail closed (any error -> no block,
her prompt is simply without it).
"""
from __future__ import annotations

import json
import math
import os
import re
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional

import memory as store
import meaning
import moment_recall as moment
import recall_policy
import transcript_vector_index as vectors

# ============================== TUNABLES =====================================
CATCH_UP_BUDGETS = {"cloud": 1200, "local": 900, "builtin": 450}
STANDALONE_SEARCH_BUDGET = 1200
FULL_TABS = 3                  # newest tabs that get summary + last lines
MAX_TABS = 40                  # other tabs looked at, at most (the budget usually stops sooner)
SUMMARY_CHARS = 420            # a full tab's summary, at most
LAST_LINE_CHARS = 160          # each of its last lines, at most
LAST_LINES = 2                 # the user's last line + her reply to it
SHORT_CHARS = 110              # an older tab's one-line mention, at most

SEARCH_RESULTS = 3             # standalone ranked search results
SEARCH_RARE_SHARE = 0.01       # a query word in at most this share of exchanges is "rare" ...
SEARCH_RARE_MIN = 5            # ... (or in at most this many) - a match needs one
SEARCH_UNIQUE_HITS = 2         # a rare NAME this unique is a match on its own
SEARCH_TAIL_SHARE = 0.5        # other matches need at least this share of the best one's score
SEARCH_COMMON_SHARE = 0.08     # a term in more than this share of exchanges = stop word ...
SEARCH_COMMON_MIN = 12         # ... and in more than this many (small histories)
SEARCH_MAX_TERMS = 40          # rarest non-common query terms kept at most
SEARCH_SCAN_TERMS = 256        # bounded scan of unique query terms before dropping common words
CAPTION_QUERY_WEIGHT = 0.6     # lower recall weight for photo caption vs typed query
SEARCH_RANK_OFFSET = 5         # reciprocal-rank fusion balances keyword and semantic hits
SEARCH_RENDER_POOL = 128       # candidates rechecked against the transcript before rendering
PASSAGE_CHARS = 160
STEM_FROM = 5                  # words this long also match their other forms ...
STEM_MIN = 4                   # ... by their first letters: at least this many,
STEM_CUT = 2                   # ... the word minus this many end letters

LEARN_ON_LEAVE_MIN = 6         # new messages in the tab left (user + her) to learn now

DEFAULTS = {"catch_up": True, "search": True}
# Scripts written without spaces between words (Unicode character-name
# prefixes). Text in these is searched by 2-letter pieces; everything else by
# words. Add a script here to change how it is searched.
UNSPACED_SCRIPTS = ("CJK", "HIRAGANA", "KATAKANA", "HANGUL", "THAI", "LAO",
                    "KHMER", "MYANMAR", "TIBETAN", "HALFWIDTH KATAKANA",
                    "IDEOGRAPHIC", "YI ", "BOPOMOFO")

CATCH_UP_LABEL = (
    "YOUR OTHER CHATS (what you and the user talked about in your OTHER chat "
    "tabs, newest first - you remember these yourself; bring them up only when "
    "it fits, and never mix them up with this chat; their files are not in front "
    "of you - describe only what is written here):\n")
SEARCH_LABEL = moment.LABEL
RECALL_INSTRUCTION = moment.INSTRUCTION
# =============================================================================

SETTINGS_FILE = "cross_tab.json"


# ---------------------------------------------------------------- settings --

def _settings_path() -> str:
    return os.path.join(store.DATA_DIR, SETTINGS_FILE)


def load_settings() -> Dict[str, bool]:
    """Both switches; a missing or broken file means the defaults."""
    out = dict(DEFAULTS)
    try:
        with open(_settings_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        for key in DEFAULTS:
            if isinstance(data.get(key), bool):
                out[key] = data[key]
    except Exception:
        pass
    return out


def save_settings(changes: Dict[str, object]) -> Dict[str, bool]:
    """Change one or both switches (unknown keys / non-booleans: ValueError)."""
    current = load_settings()
    was_searching = current["search"]
    for key, value in (changes or {}).items():
        if key not in DEFAULTS or not isinstance(value, bool):
            raise ValueError(f"Unknown setting or not on/off: {key}")
        current[key] = value
    path = _settings_path()
    tmp = path + ".tmp"
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(current, f)
    os.replace(tmp, path)
    if current["search"] and not was_searching:
        vectors.search_reenabled(store.PATH_TO_MEMORY)
    return current


def catch_up_on() -> bool:
    return load_settings()["catch_up"]


def search_on() -> bool:
    return load_settings()["search"]


# ------------------------------------------------------------------ budget --

def _brain() -> str:
    try:
        import builtin_llm
        if builtin_llm.active():
            return "builtin"
        import llm
        return "local" if llm._is_local_host(llm._configured_server_url()) else "cloud"
    except Exception:
        return "cloud"


def reserve_tokens() -> int:
    """Room the history gives up for these blocks - built-in model only (its
    context window is fixed and small; other brains have room to spare)."""
    if _brain() != "builtin":
        return 0
    return CATCH_UP_BUDGETS["builtin"] if catch_up_on() else 0


def _tokens(text: str) -> int:
    return store.estimate_tokens(text)


def _clip(text: str, limit: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _day(stamp: str) -> str:
    """'2026-11-12 18:30' -> 'Thu 12 Nov 2026' (a date, so the text stays the
    same all day - the prompt cache needs it unchanged)."""
    try:
        d = datetime.fromisoformat(str(stamp))
        return d.strftime("%a ") + str(d.day) + d.strftime(" %b %Y")
    except (TypeError, ValueError):
        return str(stamp or "")[:10]


# ---------------------------------------------------------------- catch-up --

def _her_line(row) -> str:
    # Her lines as the chat history shows them to her: the spoken (Japanese)
    # line when there is one.
    if row["role"] == "assistant":
        return row["japanese"] or row["content"] or ""
    return store._user_context(row["content"], row["id"], row.get("touch"), row.get("action_cutoff"))


def _have_chats() -> bool:
    """Never create a chat database just to read it (a fresh install, or a
    test without one)."""
    return os.path.exists(store.PATH_TO_MEMORY)


def _dicts(cursor, sql: str, params=()) -> List[dict]:
    """Run one query; rows as dicts by column name (the store's connections
    are wrapped, so a row_factory cannot be set on them)."""
    result = cursor.execute(sql, params)
    names = [d[0] for d in result.description]
    return [dict(zip(names, row)) for row in result.fetchall()]


def _other_tabs(current: int) -> List[Dict[str, object]]:
    """Other tabs with at least one user message, newest activity first."""
    if not _have_chats():
        return []
    conn = store._connect_db()
    try:
        c = conn.cursor()
        store._ensure_messages_table(c)
        cutoff = store.action_line_cutoff(c)
        tabs = _dicts(c,
            "SELECT c.id, c.title, COALESCE(c.rolling_summary, '') AS summary, "
            "       MAX(m.created_at) AS last_at, MAX(m.id) AS last_id "
            "FROM conversations c JOIN messages m ON m.conversation_id = c.id "
            "WHERE c.id != ? AND COALESCE(m.active, 1) = 1 "
            "GROUP BY c.id HAVING SUM(CASE WHEN m.role = 'user' THEN 1 ELSE 0 END) > 0 "
            "ORDER BY last_at DESC, last_id DESC", (int(current),))
        tabs = tabs[:MAX_TABS]
        for tab in tabs:
            last = _dicts(c,
                "SELECT id, role, content, japanese, touch FROM messages "
                "WHERE conversation_id = ? AND COALESCE(active, 1) = 1 "
                "AND COALESCE(aside, 0) = 0 AND role IN ('user', 'assistant') "
                "ORDER BY id DESC LIMIT 6", (tab["id"],))
            lines, seen_user = [], False
            for r in last:                      # newest first
                if r["role"] == "user":
                    lines.append(("User", store._user_context(r["content"], r["id"], r["touch"], cutoff)))
                    seen_user = True
                    break
                if not lines:
                    lines.append(("You", _her_line(r)))
            tab["last"] = list(reversed(lines)) if seen_user else lines
    finally:
        conn.close()
    return tabs


def _short(head: str, tab: dict) -> str:
    """An older tab in one line: its summary, else the user's last line."""
    gist = tab["summary"] or next((text for who, text in tab.get("last", []) if who == "User"), "")
    return head + (": " + _clip(gist, SHORT_CHARS) if gist.strip() else "")


def catch_up_block(conversation_id=None, budget: Optional[int] = None) -> Optional[dict]:
    """The catch-up note as one system message, or None (switch off, no other
    tabs, or any error)."""
    try:
        if not catch_up_on():
            return None
        current = store.load_active_conversation() if conversation_id is None else int(conversation_id)
        budget = CATCH_UP_BUDGETS[_brain()] if budget is None else budget
        tabs = _other_tabs(current)
        if not tabs:
            return None
        parts, used = [], _tokens(CATCH_UP_LABEL)
        for i, tab in enumerate(tabs):
            title = _clip(str(tab["title"] or "New chat"), 60)
            head = f'- "{title}" (last talked {_day(tab["last_at"])})'
            if i < FULL_TABS:
                bits = []
                if tab["summary"].strip():
                    bits.append(_clip(tab["summary"], SUMMARY_CHARS))
                last = "; ".join(f'{who}: "{_clip(text, LAST_LINE_CHARS)}"'
                                 for who, text in tab.get("last", [])[-LAST_LINES:] if text.strip())
                if last:
                    bits.append("Last: " + last)
                line = head + ": " + " ".join(bits) if bits else head
            else:
                line = _short(head, tab)
            cost = _tokens(line) + 1
            if used + cost > budget:
                if i < FULL_TABS:           # a full one does not fit: try it short
                    line = _short(head, tab)
                    cost = _tokens(line) + 1
                if used + cost > budget:
                    break
            parts.append(line)
            used += cost
        if not parts:
            return None
        return {"role": "system", "content": CATCH_UP_LABEL + "\n".join(parts)}
    except Exception as exc:
        print(f"[Amadeus] cross-tab catch-up skipped: {exc!r}")
        return None


# ------------------------------------------------------------------ search --

_unspaced_cache: Dict[str, bool] = {}


def _is_word_char(ch: str) -> bool:
    """Word character including Unicode combining marks (Mn/Mc/Me) so Hindi,
    Tamil, and other Indic/accented scripts stay whole instead of splitting."""
    if ch == "_" or ch.isalnum():
        return True
    return unicodedata.category(ch) in ("Mn", "Mc", "Me")


def _iter_word_runs(text: str):
    """Yield ``(start, end, word)`` runs preserving Unicode combining marks."""
    start = -1
    for i, ch in enumerate(text):
        if _is_word_char(ch):
            if start < 0:
                start = i
        elif start >= 0:
            yield start, i, text[start:i]
            start = -1
    if start >= 0:
        yield start, len(text), text[start:]


def _normal(text: str) -> str:
    """Same form for the query and the messages: NFKC (full-width -> normal,
    compatibility forms folded) + casefold (case-insensitive in every script)."""
    return unicodedata.normalize("NFKC", text or "").casefold()


def _unspaced(ch: str) -> bool:
    hit = _unspaced_cache.get(ch)
    if hit is None:
        name = unicodedata.name(ch, "")
        hit = name.startswith(UNSPACED_SCRIPTS)
        _unspaced_cache[ch] = hit
    return hit


def query_terms(text: str, *, limit: Optional[int] = SEARCH_MAX_TERMS) -> List[str]:
    """Search terms, in any language: whole words where the script uses
    spaces, 2-letter pieces where it does not (a run mixing both is split at
    the change). Single letters are dropped."""
    terms: List[str] = []
    for _, _, run in _iter_word_runs(_normal(text)):
        piece, kind = "", None
        for ch in run + "\0":
            k = None if ch == "\0" else _unspaced(ch)
            if k != kind and piece:
                if kind:
                    terms.extend(piece[i:i + 2] for i in range(len(piece) - 1))
                elif len(piece) >= 2:
                    terms.append(piece)
                piece = ""
            if ch != "\0":
                piece += ch
            kind = k
    out, seen = [], set()
    for t in terms:
        if t not in seen:
            seen.add(t)
            out.append(t)
            if limit is not None and len(out) >= limit:
                break
    return out


def name_terms(text: str) -> set:
    """Words that look like names in the user's own writing: capitalised
    after the start of a sentence, or holding a digit (Gaviscon, Genshin,
    RTX5090). Only cased scripts have capitals, so elsewhere this is empty."""
    out = set()
    text = unicodedata.normalize("NFKC", text or "")
    for start, _, word in _iter_word_runs(text):
        before = text[:start].rstrip()
        sentence_start = not before or before[-1] in ".!?。！？\n"
        if any(ch.isdigit() for ch in word) or (word[:1].isupper() and not sentence_start):
            out.add(word.casefold())
    return out


def _match_word(text: str, needle: str, *, exact: bool) -> bool:
    """Boundary-aware match that treats Unicode combining marks as word chars."""
    pos = text.find(needle)
    nlen = len(needle)
    tlen = len(text)
    while pos != -1:
        left_ok = (pos == 0) or (not _is_word_char(text[pos - 1]))
        if left_ok:
            if not exact:
                return True
            end = pos + nlen
            if end == tlen or not _is_word_char(text[end]):
                return True
        pos = text.find(needle, pos + 1)
    return False


def _solo_matcher(term: str):
    """Full-word-prefix matcher for single-term entity recall: 'bridget'
    matches 'bridget', 'bridgets', 'bridget-chan', 'bridgette', but NEVER
    chops 2 letters off to match unrelated words like 'bridge'."""
    if any(_unspaced(ch) for ch in term):
        return lambda text: term in text
    if len(term) >= STEM_FROM:
        return lambda text: term in text and _match_word(text, term, exact=False)
    return lambda text: term in text and _match_word(text, term, exact=True)


def _matcher(term: str):
    """A test for one term. 2-letter pieces (unspaced scripts) match anywhere.
    Words match at the START of a word, and a word of STEM_FROM+ letters
    also matches its other forms by its first letters (user/users,
    suggest/suggestion, plan/planned) - a crude, language-neutral stemmer;
    shorter words must match whole ('cat' never hits 'category')."""
    if any(_unspaced(ch) for ch in term):
        return lambda text: term in text
    # Avoid splitting a trailing combining mark when stemming Indic words.
    if len(term) >= STEM_FROM:
        cut = max(STEM_MIN, len(term) - STEM_CUT)
        while cut < len(term) and unicodedata.category(term[cut]) in ("Mn", "Mc", "Me"):
            cut += 1
        stem = term[:cut]
        return lambda text: stem in text and _match_word(text, stem, exact=False)
    return lambda text: term in text and _match_word(text, term, exact=True)


def _candidates(ids=None) -> List[dict]:
    if (ids is not None and not ids) or not _have_chats():
        return []
    conn = store._connect_db()
    try:
        return vectors.source_rows(conn, ids)
    finally:
        conn.close()


def _solo_cut_for(n: int) -> int:
    """Maximum exchange frequency for a single term to count as rare on direct asks.
    Always stays <= 25% of corpus size so tiny 1-3 exchange histories never treat
    everyday words ('the', 'about') as unique entities."""
    if n < 4:
        return 0
    return min(int(n * 0.25), max(int(recall_policy.SOLO_TERM_MIN_HITS), int(recall_policy.SOLO_TERM_MAX_SHARE * n)))


def _is_solo_candidate(term: str, df: int, solo_cut: float) -> bool:
    if solo_cut <= 0 or df <= 0 or df > solo_cut:
        return False
    if any(_unspaced(ch) for ch in term):
        return True
    return len(term) >= int(recall_policy.SOLO_TERM_MIN_CHARS)


def _keyword_ranks(query, units, *, caption_text="", caption_weight=CAPTION_QUERY_WEIGHT,
                   followup_texts=(), followup_weight=None, direct=False):
    typed_scanned = query_terms(query, limit=SEARCH_SCAN_TERMS)
    cap_w = max(0.0, min(1.0, float(caption_weight))) if caption_text else 0.0
    fu_w = float(recall_policy.FOLLOWUP_WEIGHT if followup_weight is None else followup_weight)
    fu_w = max(0.0, min(1.0, fu_w))

    term_mult: Dict[str, float] = {t: 1.0 for t in typed_scanned}
    typed_set = set(typed_scanned)
    followup_set: set = set()
    scanned = list(typed_scanned)
    if caption_text and cap_w > 0.0:
        seen = set(scanned)
        cap_room = max(0, SEARCH_SCAN_TERMS - len(scanned))
        if cap_room:
            for t in query_terms(caption_text, limit=SEARCH_SCAN_TERMS):
                if t not in seen:
                    seen.add(t)
                    scanned.append(t)
                    term_mult[t] = cap_w
                    if len(scanned) >= SEARCH_SCAN_TERMS:
                        break
    scanned_count = len(scanned)
    if not units or (not scanned and not followup_texts):
        return [], {}, set(), [], scanned_count
    n = len(units)
    common_cut = max(SEARCH_COMMON_MIN, SEARCH_COMMON_SHARE * n)
    solo_cut = _solo_cut_for(n)

    def _scan_terms(terms_list, start_pos=0):
        found = []
        unseen = []
        for offset, t in enumerate(terms_list):
            stem_test = _matcher(t)
            stem_where = []
            too_common = False
            for i, u in enumerate(units):
                if stem_test(u["text"]):
                    stem_where.append(i)
                    if len(stem_where) > common_cut:
                        too_common = True
                        break
            if too_common:
                continue  # stop word in this user's own history
            if not stem_where:
                unseen.append(t)
                continue
            # Use the stemmed document frequency (`len(stem_where)`) to judge
            # rarity (so plural "conversations" still sees all 31 uses of
            # "conversation"), while using the full-word-prefix `_solo_matcher`
            # on direct asks so "bridget" never matches "bridge"!
            if direct and _is_solo_candidate(t, len(stem_where), solo_cut):
                exact_test = _solo_matcher(t)
                where = [i for i in stem_where if exact_test(units[i]["text"])]
                if not where:
                    unseen.append(t)
                    continue
                df_for_rank = len(stem_where)
            else:
                where = stem_where
                df_for_rank = len(stem_where)
            found.append((df_for_rank, start_pos + offset, t, where))
        return found, unseen

    surviving, unseen_scanned = _scan_terms(scanned, start_pos=0)

    # Follow-up subject carry-over ("what do you know about her?"):
    # only if the current typed turn has NO solo-rare subject of its own AND
    # introduces NO brand-new unseen topic word (which signals a topic change),
    # pull rare subject terms from the most recent prior user turn that has one.
    has_typed_subject = any(
        t in typed_set and _is_solo_candidate(t, df, solo_cut)
        for df, _, t, _ in surviving
    )
    typed_names = name_terms(query)
    has_new_topic = any(
        t in typed_set and (
            t in typed_names
            or (not any(_unspaced(ch) for ch in t) and len(t) >= 7)
        )
        for t in unseen_scanned
    )
    if (not has_typed_subject and not has_new_topic and followup_texts
            and fu_w > 0.0 and (direct or len(typed_scanned) <= 8)):
        seen = set(scanned)
        next_pos = len(scanned)
        for prior_text in followup_texts:
            prior_terms = [t for t in query_terms(prior_text, limit=SEARCH_SCAN_TERMS) if t not in seen]
            if not prior_terms:
                continue
            prior_hits, _ = _scan_terms(prior_terms, start_pos=next_pos)
            prior_subjects = [item for item in prior_hits if _is_solo_candidate(item[2], item[0], solo_cut)]
            if prior_subjects:
                for item in prior_subjects:
                    _, _, t, _ = item
                    seen.add(t)
                    term_mult[t] = fu_w
                    followup_set.add(t)
                surviving.extend(prior_subjects)
                scanned_count += len(prior_subjects)
                break
            next_pos += len(prior_terms)

    if not surviving:
        return [], {}, set(), [], scanned_count
    # Keep the SEARCH_MAX_TERMS rarest non-common terms (lowest df, tie-broken
    # by query order), then restore original query order so _cue_group_count
    # keeps adjacent unspaced bigrams grouped accurately.
    rarest = sorted(surviving, key=lambda item: (item[0], item[1]))[:SEARCH_MAX_TERMS]
    rarest.sort(key=lambda item: item[1])
    kept_terms = [t for _, _, t, _ in rarest]
    hits = {t: where for _, _, t, where in rarest}
    names = name_terms(query)
    if caption_text and cap_w > 0.0:
        names = names | name_terms(caption_text)
    norm_query = _normal(query)
    if direct:
        idf_pow = float(recall_policy.DIRECT_IDF_POWER)
        name_boost = float(recall_policy.DIRECT_NAME_BOOST)
        rep_boost = float(recall_policy.DIRECT_REPEAT_BOOST)
        weights = {}
        for df, _, t, _ in rarest:
            idf = math.log((n + 1) / (df + 0.5))
            w = term_mult.get(t, 1.0) * (idf ** idf_pow)
            if t in names:
                w *= name_boost
            if t in typed_set and len(t) >= 3 and norm_query.count(t) >= 2:
                w *= rep_boost
            weights[t] = w
    else:
        weights = {t: term_mult.get(t, 1.0) * math.log((n + 1) / (df + 0.5)) for df, _, t, _ in rarest}
    # The topic is carried by the RARE words of the query (rare in this
    # user's own history - so it works the same in every language).
    # On non-direct turns: a match needs a rare word plus a second cue (or a
    # capitalised/digit name seen <= SEARCH_UNIQUE_HITS times).
    # On DIRECT recall asks: any single rare typed/follow-up term (any case,
    # any script, up to solo_cut exchanges) qualifies on its own.
    rare_cut = max(SEARCH_RARE_MIN, SEARCH_RARE_SHARE * n)
    if direct:
        rare = {
            t for t in weights
            if len(hits[t]) <= rare_cut
            or ((t in typed_set or t in followup_set) and _is_solo_candidate(t, len(hits[t]), solo_cut))
        }
    else:
        rare = {t for t in weights if len(hits[t]) <= rare_cut}
    if not rare:
        return [], {}, set(), kept_terms, scanned_count
    score: Dict[int, float] = {}
    cues: Dict[int, set] = {}
    unique: Dict[int, bool] = {}
    solo: Dict[int, bool] = {}
    for t, w in weights.items():
        is_solo_term = (
            direct
            and (t in typed_set or t in followup_set)
            and _is_solo_candidate(t, len(hits[t]), solo_cut)
        )
        for i in hits[t]:
            score[i] = score.get(i, 0.0) + w
            cues.setdefault(i, set()).add(t)
            if t in rare and t in names and len(hits[t]) <= SEARCH_UNIQUE_HITS:
                unique[i] = True
            if is_solo_term:
                solo[i] = True
    holders = {i for t in rare for i in hits[t]}
    good = [i for i in holders if _distinct_cues(cues[i]) or unique.get(i) or solo.get(i)]
    if not good:
        return [], cues, rare, kept_terms, scanned_count
    best = max(score[i] for i in good)
    ranked = sorted((i for i in good if score[i] >= SEARCH_TAIL_SHARE * best),
                    key=lambda i: (score[i], units[i]["first"]["id"]), reverse=True)
    return ranked, cues, rare, kept_terms, scanned_count


def _distinct_cues(cues):
    # Adjacent bigrams from one three-character fragment only count once.
    return len(cues) >= moment.LEXICAL_CUES and any(
        not (_unspaced(a[0]) and _unspaced(b[0]) and (a[-1] == b[0] or b[-1] == a[0]))
        for a in cues for b in cues if a < b
    )


def _cue_group_count(terms, cues):
    """Count matched words and runs of overlapping bigrams in query order."""
    count = 0
    previous = ""
    for term in terms:
        if term not in cues:
            previous = ""
            continue
        if not (previous and _unspaced(previous[0]) and _unspaced(term[0])
                and previous[-1] == term[0]):
            count += 1
        previous = term
    return count


def _passage(text, terms):
    # Preserve original offsets while scoring language-neutral word/bigram cues.
    if len(text) <= PASSAGE_CHARS:
        return 0, len(text)
    tests = [(term, _matcher(term)) for term in terms]
    spans = re.finditer(r"[^.!?。！？\n]+[.!?。！？]*", text)
    if not tests:
        return 0, min(len(text), PASSAGE_CHARS)
    best, location = 0, 0
    for span in spans:
        for start in range(span.start(), span.end(), PASSAGE_CHARS // 2):
            # Related cues can straddle a sentence boundary within the quote.
            value = text[start:start + PASSAGE_CHARS]
            area = _normal(value)
            matches = [term for term, test in tests if test(area)]
            if len(matches) > best:
                offsets = [area.find(term) for term in matches if term in area]
                best = len(matches)
                offset = min(offsets, default=0) if len(area) == len(value) else 0
                location = start + offset
    return location, min(len(text), location + PASSAGE_CHARS)


def _quote_key(text):
    return " ".join(word for _, _, word in _iter_word_runs(_normal(text)))


def _prompt_texts(messages):
    for message in messages:
        content = message.get("content")
        if isinstance(content, str):
            yield content
        elif isinstance(content, list):
            yield from (p["text"] for p in content
                        if isinstance(p, dict) and isinstance(p.get("text"), str))


def _latest_users():
    conn = store._connect_db()
    try:
        return tuple(row[0] for row in conn.execute(
            "SELECT id FROM messages WHERE role = 'user' AND touch IS NULL ORDER BY id DESC LIMIT ?",
            (moment.TURN_WINDOW,),
        ))
    finally:
        conn.close()


@dataclass
class _Anchor:
    tab: list
    index: int
    rows: tuple
    matched: int
    cosine: float
    score: float
    keyword: bool
    cues: set
    rare_cues: set

    @property
    def exchange(self):
        return self.tab[self.index]


class ReplySearch:
    """A reply's transcript snapshot and one semantic query, shared by retries."""

    def __init__(self, query, conversation_id, *, excluded_ids=(), answering_id=None, now=None,
                 caption_text="", caption_weight=CAPTION_QUERY_WEIGHT,
                 prior_user_texts=()):
        self.query = query or ""
        self.caption_text = (caption_text or "").strip()
        try:
            self.caption_weight = max(0.0, min(1.0, float(caption_weight)))
        except (TypeError, ValueError):
            self.caption_weight = CAPTION_QUERY_WEIGHT
        self.prior_user_texts = tuple(
            str(t).strip() for t in (prior_user_texts or ()) if str(t or "").strip()
        )[:int(recall_policy.FOLLOWUP_TURNS)]
        self.current = conversation_id
        self.excluded = set(excluded_ids)
        self.answering_id = answering_id
        self.now = now
        self.tabs = None
        self.semantic = None
        self.seeded_embedded = None
        self.typed_vector = None
        self.vector_reused = False
        self.ranks = {}
        self.last_diag = None
        self._followup_cache: Dict[frozenset, Optional[str]] = {}

    def seed_vector(self, fingerprint, vector, *, query_text=None, typed_vector=None,
                    caption_text=None, caption_weight=None) -> bool:
        """Accept a precomputed fingerprinted query vector from /context so chat
        search skips a second /embed round-trip when the query text matches."""
        if not fingerprint or not vector:
            return False
        expected_typed = vectors._embedding_prefix((self.query or "").strip())
        expected_cap = (
            vectors._embedding_prefix(self.caption_text)
            if (self.caption_text and self.caption_weight > 0.0)
            else ""
        )
        if not expected_typed and not expected_cap:
            return False
        if query_text is not None:
            actual = (str(query_text) or "").strip()
            if actual != expected_typed:
                return False
        elif expected_cap and not caption_text:
            return False
        if expected_cap:
            actual_cap = (str(caption_text) or "").strip() if caption_text is not None else ""
            if actual_cap != expected_cap:
                return False
            if caption_weight is not None:
                try:
                    if abs(float(caption_weight) - self.caption_weight) > 1e-6:
                        return False
                except (TypeError, ValueError):
                    return False
        elif caption_text:
            return False
        normalized = vectors.normalize_query_vector(fingerprint, vector)
        if normalized is None:
            return False
        self.seeded_embedded = normalized
        if typed_vector is not None and expected_typed:
            norm_typed = vectors.normalize_query_vector(fingerprint, typed_vector)
            if norm_typed is not None:
                self.typed_vector = norm_typed[1]
        self.vector_reused = True
        return True

    def prefetch(self):
        if self.answering_id is not None and self.seeded_embedded is None:
            sem_query = (self.query or "").strip() or self.caption_text
            if sem_query:
                self.semantic = vectors.begin_query(sem_query, frozenset(), store.PATH_TO_MEMORY,
                                                    prefetch=True)

    def _ensure_tabs(self):
        if self.tabs is None:
            rows = _candidates()
            if self.answering_id is not None:
                self.excluded.update(r["id"] for r in rows if r["id"] >= self.answering_id)
            self.tabs = moment.exchanges(rows)

    def _ensure_semantic(self, visible):
        if self.semantic is None:
            sem_query = (self.query or "").strip() or self.caption_text
            if self.seeded_embedded is not None:
                self.semantic = vectors.begin_query(
                    sem_query, self.excluded | visible, store.PATH_TO_MEMORY,
                    embedded=self.seeded_embedded,
                )
            elif sem_query:
                self.semantic = vectors.begin_query(
                    sem_query, self.excluded | visible, store.PATH_TO_MEMORY,
                )

    def _build_units(self, masked):
        units, positions = [], []
        for tab in self.tabs.values():
            for index, exchange in enumerate(tab):
                rows = tuple(row for row in exchange.rows if row["id"] not in masked)
                if rows:
                    text = "\n".join((row["content"] or "") + "\n" + (row["japanese"] or "")
                                     for row in rows)
                    units.append({"first": rows[0], "rows": rows, "text": _normal(text)})
                    positions.append((tab, index))
        return units, positions

    def followup_subject(self, verbatim_message_ids=()) -> Optional[str]:
        """Return a carried-over prior user turn text for sidecar recall when
        the current message has no standalone subject of its own (e.g. 'what
        do you know about her?'), or None on a self-contained turn / topic change."""
        if not self.prior_user_texts:
            return None
        visible = frozenset(verbatim_message_ids)
        if visible in self._followup_cache:
            return self._followup_cache[visible]
        self._ensure_tabs()
        units, _ = self._build_units(self.excluded | visible)
        if not units:
            self._followup_cache[visible] = None
            return None
        n = len(units)
        common_cut = max(SEARCH_COMMON_MIN, SEARCH_COMMON_SHARE * n)
        solo_cut = _solo_cut_for(n)
        typed_terms = query_terms(self.query, limit=SEARCH_SCAN_TERMS)

        def _term_df(t):
            # Judge rarity by stemmed df so plural/inflected everyday words
            # ("conversations", "tried") are recognized as common.
            test = _matcher(t)
            cnt = 0
            for u in units:
                if test(u["text"]):
                    cnt += 1
                    if cnt > common_cut:
                        return -1  # too common
            return cnt

        typed_names = name_terms(self.query)
        for t in typed_terms:
            df = _term_df(t)
            if df == -1:
                continue
            if _is_solo_candidate(t, df, solo_cut):
                self._followup_cache[visible] = None
                return None
            if df == 0 and (
                t in typed_names
                or (not any(_unspaced(ch) for ch in t) and len(t) >= 7)
            ):
                # Brand-new unseen entity/topic word -> do not carry over prior subject.
                self._followup_cache[visible] = None
                return None

        for prior_text in self.prior_user_texts:
            for t in query_terms(prior_text, limit=SEARCH_SCAN_TERMS):
                df = _term_df(t)
                if df > 0 and _is_solo_candidate(t, df, solo_cut):
                    result = prior_text[:int(recall_policy.FOLLOWUP_MAX_CHARS)].strip()
                    self._followup_cache[visible] = result or None
                    return self._followup_cache[visible]
        self._followup_cache[visible] = None
        return None

    def _resolve_direct(self, direct):
        if direct is not None:
            return bool(direct)
        typed_text = (self.query or "").strip()
        if not typed_text:
            # Photo-only turn: visual captions never trigger direct recall.
            return False
        embedded = getattr(self.semantic, "embedded", None) or self.seeded_embedded
        _, vector = embedded if embedded else (None, meaning.cached_vector(self.query))
        if self.caption_text:
            typed_vec = (
                self.typed_vector
                if self.typed_vector is not None
                else meaning.cached_vector(typed_text)
            )
            return moment.direct_question(typed_vec) is True
        return moment.direct_question(vector) is True

    def _rank(self, verbatim_message_ids, *, include_direct_fallback=False, direct=False):
        visible = frozenset(verbatim_message_ids)
        cache_key = visible, bool(include_direct_fallback), bool(direct)
        if cache_key in self.ranks:
            return self.ranks[cache_key]
        self._ensure_tabs()
        self._ensure_semantic(visible)
        masked = self.excluded | visible
        matches = self.semantic.hits(masked) if self.semantic else {}
        units, positions = self._build_units(masked)
        keyword, cues, rare, kept_terms, scanned_count = _keyword_ranks(
            self.query,
            units,
            caption_text=self.caption_text,
            caption_weight=self.caption_weight,
            followup_texts=self.prior_user_texts,
            direct=bool(direct),
        )
        keyword_set = set(keyword)
        semantic = {}
        all_scores = {}
        for i, unit in enumerate(units):
            for row in unit["rows"]:
                hit = matches.get(row["id"])
                if hit and hit[0] == vectors.content_hash(row):
                    cosine = hit[1]
                    all_scores[row["id"]] = cosine
                    if cosine > semantic.get(i, (-1.0, 0))[0]:
                        semantic[i] = (cosine, row["id"])
        semantic_order = sorted(
            semantic,
            key=lambda i: (semantic[i][0], units[i]["first"]["id"]), reverse=True)
        semantic_rank = [i for i in semantic_order if semantic[i][0] >= moment.DIRECT_COSINE]
        if direct and keyword_set:
            # On direct memory asks where rare-term keyword matches exist, drop
            # mediocre semantic-only matches (e.g. "from our old conversations")
            # so they cannot outrank actual entity matches.
            sem_floor = float(recall_policy.DIRECT_KEYWORD_OVERRIDES_COSINE)
            semantic_rank = [
                i for i in semantic_rank
                if i in keyword_set or semantic[i][0] >= sem_floor
            ]
        # Keep a single well-separated match for a direct request when both ranks are empty.
        if include_direct_fallback and not (keyword or semantic_rank) and semantic_order:
            best = semantic_order[0]
            rival = semantic[semantic_order[1]][0] if len(semantic_order) > 1 else 0.0
            cosine = semantic[best][0]
            if cosine >= moment.DIRECT_FALLBACK_COSINE and cosine >= rival + moment.SCENE_LEAD:
                semantic_rank.append(best)
        fused = {}
        kw_boost = float(recall_policy.DIRECT_KEYWORD_RRF_BOOST) if direct else 1.0
        for rank, i in enumerate(keyword, start=1):
            fused[i] = fused.get(i, 0.0) + kw_boost / (SEARCH_RANK_OFFSET + rank)
        for rank, i in enumerate(semantic_rank, start=1):
            fused[i] = fused.get(i, 0.0) + 1.0 / (SEARCH_RANK_OFFSET + rank)
        order = sorted(fused, key=lambda i: (fused[i], units[i]["first"]["id"]), reverse=True)
        ranked = []
        for i in order[:SEARCH_RENDER_POOL]:
            tab, index = positions[i]
            rows = units[i]["rows"]
            matched = semantic.get(i, (0.0, 0))[1]
            lexical = cues.get(i, set())
            if i in keyword_set and semantic.get(i, (0.0,))[0] < moment.DIRECT_COSINE:
                tests = [_matcher(t) for t in lexical]
                matched = max(rows, key=lambda row: sum(test(_normal(_her_line(row))) for test in tests))["id"]
            ranked.append(_Anchor(tab, index, rows, matched, semantic.get(i, (0.0,))[0],
                                  fused[i], i in keyword_set, lexical, lexical & rare))
        result = ranked, all_scores, kept_terms, scanned_count
        self.ranks[cache_key] = result
        return result

    def _scenes(self, verbatim_message_ids, prompt_messages, direct, *, diag_sink=None):
        visible = frozenset(verbatim_message_ids)
        self._ensure_tabs()
        self._ensure_semantic(visible)
        resolved_direct = self._resolve_direct(direct)
        if diag_sink is not None:
            diag_sink["direct"] = bool(resolved_direct)
        anchors, scores, kept_terms, scanned_count = self._rank(
            visible,
            include_direct_fallback=resolved_direct or direct is not False,
            direct=resolved_direct,
        )
        if diag_sink is not None:
            diag_sink["terms_kept"] = len(kept_terms)
            diag_sink["terms_scanned"] = scanned_count
            if scores:
                top_sorted = sorted(scores.items(), key=lambda kv: (kv[1], kv[0]), reverse=True)
                diag_sink["top_candidates"] = [(mid, round(cos, 3)) for mid, cos in top_sorted[:3]]
        if not anchors:
            return
        embedded = getattr(self.semantic, "embedded", None) or self.seeded_embedded
        fingerprint = embedded[0] if embedded else None
        direct = resolved_direct
        if not direct and self.answering_id is None:
            return

        masked = self.excluded | set(verbatim_message_ids)
        prompt = [" " + _quote_key(text) + " " for text in _prompt_texts(prompt_messages)]
        nearby = {}
        for candidate in anchors[:moment.SCENE_POOL]:
            lo = max(0, candidate.index - moment.NEIGHBORS)
            hi = candidate.index + moment.NEIGHBORS + 1
            nearby.update((row["id"], row) for exchange in candidate.tab[lo:hi] for row in exchange.rows)
        fresh = {r["id"]: r for r in _candidates(tuple(nearby))}
        indexed = vectors.scene_vectors(store.PATH_TO_MEMORY, list(fresh.values()), fingerprint)
        terms = kept_terms or query_terms(self.query) or (query_terms(self.caption_text) if self.caption_text else [])
        term_set = set(terms)
        latest = _latest_users() if not direct else ()
        safe = {}
        shown = {}

        def rows_for(exchange):
            mid = exchange.first["id"]
            if mid in shown:
                return shown[mid]
            rows = []
            seen = set()
            for row in exchange.rows:
                text = _her_line(row)
                key = _quote_key(text)
                if row["id"] in masked or not key or key in seen:
                    continue
                clips = [key, *(_quote_key(_clip(text, n)) for n in (LAST_LINE_CHARS, SHORT_CHARS))]
                if any(f" {clip} " in p for p in prompt for clip in clips if clip):
                    continue
                seen.add(key)
                rows.append(row)
            shown[mid] = tuple(rows)
            return shown[mid]

        def eligible(exchange, *, anchor=False):
            if any(row["id"] in self.excluded or fresh.get(row["id"]) != row for row in exchange.rows):
                return False
            rows = rows_for(exchange)
            if not rows:
                return False
            if exchange.first["id"] not in safe:
                safe[exchange.first["id"]] = all(
                    moment.sensitive(row, indexed.get(row["id"])) is False for row in exchange.rows)
            if safe[exchange.first["id"]]:
                return True
            if not direct:
                return False
            # The user invited this exchange. Adjacent sensitive or unknown
            # material needs its own connection to their request.
            return anchor or _distinct_cues(term_set & set(query_terms(moment.dialogue(exchange)))) or any(
                scores.get(row["id"], 0.0) >= moment.LEXICAL_COSINE for row in rows)

        choices = []
        for candidate in anchors[:moment.SCENE_POOL]:
            anchor = candidate.exchange
            if not eligible(anchor, anchor=True) or all(r["id"] != candidate.matched for r in rows_for(anchor)):
                continue
            scene = moment.expand(candidate.tab, candidate.index, eligible, indexed, query_terms)
            scene_rows = {row["id"] for exchange in scene for row in exchange.rows}
            rival = max((cosine for mid, cosine in scores.items() if mid not in scene_rows), default=0.0)
            lexical = bool(candidate.rare_cues and _distinct_cues(candidate.cues))
            # A weaker cosine needs a ranked keyword hit with three separate cue groups.
            strong = ((candidate.cosine >= moment.STRONG_COSINE
                       and candidate.cosine >= rival + moment.SCENE_LEAD)
                      or (candidate.cosine >= moment.LEXICAL_COSINE and lexical)
                      or (candidate.cosine >= moment.CORROBORATED_COSINE
                          and candidate.cosine >= rival + moment.CORROBORATED_LEAD
                          and candidate.keyword
                          and _cue_group_count(terms, candidate.cues) >= moment.CORROBORATED_CUE_GROUPS))
            if direct or strong or (moment.FAINT_MEMORIES and candidate.keyword):
                choices.append((candidate, scene, not strong))
        if not choices:
            return

        best = choices[0][0]

        def order(choice):
            candidate, _, _ = choice
            first = candidate.exchange.first
            shared = candidate.cues & best.cues
            repeated = (first["role"] == best.exchange.first["role"] == "user"
                        and bool(best.rare_cues) and best.rare_cues <= shared and _distinct_cues(shared))
            tied = (best.score - candidate.score <= moment.CLOSE_TIE
                    and best.cosine - candidate.cosine <= moment.CLOSE_TIE)
            if repeated:
                return (2, first["id"], 0)
            if tied:
                return (1, moment.salient(indexed.get(first["id"])), first["id"])
            return (0, candidate.score, first["id"])

        for candidate, scene, weak in sorted(choices, key=order, reverse=True):
            passage_terms = candidate.rare_cues or terms
            yield (candidate, scene, rows_for, lambda text: _passage(text, passage_terms),
                   direct, latest, weak)

    def block(self, verbatim_message_ids=(), prompt_messages=(), *, budget=None, fits=None,
              count=None, direct=None):
        """Render up to DIRECT_SCENES fresh scenes (1 on non-direct) inside room."""
        t0 = time.monotonic()
        diag = {"outcome": "none", "vector_reused": self.vector_reused}
        try:
            if not search_on():
                self.last_diag = {"outcome": "off"}
                return None
            budget = STANDALONE_SEARCH_BUDGET if budget is None else budget
            count = count or _tokens

            def within_budget(text):
                return count(text) <= budget and (fits is None or fits(text))

            if not within_budget(SEARCH_LABEL):
                diag["outcome"] = "budget_skip"
                diag["elapsed_ms"] = int((time.monotonic() - t0) * 1000)
                self.last_diag = diag
                return None
            cadence_blocked = False
            chosen_parts: List[str] = []
            chosen_keys: set = set()
            chosen_rows: set = set()
            chosen_quotes: set = set()
            first_anchor = None
            first_user_led = False
            first_stamp = None
            release_cadence = None
            secondary_candidates = []

            def _strip_header(text: str) -> str:
                if text.startswith(SEARCH_LABEL):
                    return text[len(SEARCH_LABEL):].lstrip("\n")
                return text

            def _scene_quotes(scene, rows_for):
                return {
                    _quote_key(_her_line(r))
                    for ex in scene
                    for r in rows_for(ex)
                    if _quote_key(_her_line(r))
                }

            for item in self._scenes(
                    verbatim_message_ids, prompt_messages, direct, diag_sink=diag):
                anchor, scene, rows_for, passage, user_led, latest, weak = item
                scene_keys = frozenset(exchange.key for exchange in scene)
                scene_row_ids = {row["id"] for exchange in scene for row in exchange.rows}
                scene_q = _scene_quotes(scene, rows_for)
                if not chosen_parts:
                    rendered = moment.render(scene, anchor.exchange, anchor.matched, self.current,
                                             rows_for, _her_line, passage, within_budget,
                                             now=self.now, weak=weak, user_led=user_led)
                    if not rendered:
                        continue
                    expected = {row["id"]: row for exchange in scene for row in exchange.rows}
                    if not search_on() or {row["id"]: row for row in _candidates(tuple(expected))} != expected:
                        continue
                    if not user_led:
                        allowed, release_cadence = moment.cadence.claim_for_prompt(
                            store.PATH_TO_MEMORY, self.answering_id, latest, scene_keys)
                        if not allowed:
                            cadence_blocked = True
                            continue
                    chosen_parts.append(rendered)
                    chosen_keys.update(scene_keys)
                    chosen_rows.update(scene_row_ids)
                    chosen_quotes.update(scene_q)
                    first_anchor = anchor
                    first_user_led = bool(user_led)
                    first_stamp = moment._stamp(anchor.exchange.first)
                    # Add a 2nd scene ONLY for direct single-entity asks (e.g.
                    # "who's bridget?") so a newer mention does not hide the
                    # earlier introduction; multi-cue fact updates ("where did
                    # I leave the violet telescope?") keep the single latest
                    # scene so stale facts never contradict newer ones.
                    allow_second = (
                        bool(user_led)
                        and int(recall_policy.DIRECT_SCENES) > 1
                        and bool(anchor.keyword)
                        and len(anchor.rare_cues) == 1
                    )
                    if not allow_second:
                        break
                else:
                    if (scene_keys & chosen_keys or scene_row_ids & chosen_rows
                            or (scene_q and scene_q <= chosen_quotes)):
                        continue
                    cand_stamp = moment._stamp(anchor.exchange.first)
                    if (first_stamp is not None and cand_stamp is not None
                            and abs((first_stamp - cand_stamp).total_seconds()) < moment.GAP_MINUTES * 60):
                        continue
                    secondary_candidates.append(item)

            # For a multi-mention entity (e.g. Bridget on Nov 27, Nov 28, Dec 1),
            # pair the most recent scene with the EARLIEST distinct scene (where
            # the entity was first introduced!).
            if chosen_parts and secondary_candidates:
                secondary_candidates.sort(key=lambda it: it[0].exchange.first["id"])
                for anchor, scene, rows_for, passage, user_led, latest, weak in secondary_candidates:
                    if len(chosen_parts) >= int(recall_policy.DIRECT_SCENES):
                        break
                    scene_keys = frozenset(exchange.key for exchange in scene)
                    scene_row_ids = {row["id"] for exchange in scene for row in exchange.rows}
                    scene_q = _scene_quotes(scene, rows_for)
                    if (scene_keys & chosen_keys or scene_row_ids & chosen_rows
                            or (scene_q and scene_q <= chosen_quotes)):
                        continue
                    prefix = "\n\n".join(chosen_parts) + "\n\n"
                    fits_fn = lambda text, _p=prefix: within_budget(_p + _strip_header(text))
                    rendered = moment.render(scene, anchor.exchange, anchor.matched, self.current,
                                             rows_for, _her_line, passage, fits_fn,
                                             now=self.now, weak=weak, user_led=user_led)
                    if not rendered:
                        continue
                    expected = {row["id"]: row for exchange in scene for row in exchange.rows}
                    if not search_on() or {row["id"]: row for row in _candidates(tuple(expected))} != expected:
                        continue
                    chosen_parts.append(_strip_header(rendered))
                    chosen_keys.update(scene_keys)
                    chosen_rows.update(scene_row_ids)
                    chosen_quotes.update(scene_q)

            if chosen_parts and first_anchor is not None:
                diag.update(
                    outcome="hit",
                    conv_id=first_anchor.exchange.first.get("conversation_id"),
                    anchor_id=first_anchor.matched,
                    cosine=round(float(first_anchor.cosine), 3),
                    keyword=bool(first_anchor.keyword),
                    direct=bool(first_user_led),
                    scenes=len(chosen_parts),
                    elapsed_ms=int((time.monotonic() - t0) * 1000),
                )
                self.last_diag = diag
                block = {"role": "system", "content": "\n\n".join(chosen_parts)}
                if release_cadence is not None:
                    block["_window_release_recall"] = release_cadence
                return block
            sem_status = getattr(self.semantic, "status", None)
            if cadence_blocked:
                diag["outcome"] = "cadence_skip"
            elif sem_status in ("timeout", "busy"):
                diag["outcome"] = sem_status
            else:
                diag["outcome"] = "none"
            diag["elapsed_ms"] = int((time.monotonic() - t0) * 1000)
            self.last_diag = diag
        except Exception as exc:
            diag["outcome"] = "error"
            diag["elapsed_ms"] = int((time.monotonic() - t0) * 1000)
            self.last_diag = diag
            print(f"[Amadeus] transcript recall skipped: {type(exc).__name__}")
        return None


def prepare_search(query, conversation_id, **kwargs):
    has_query = isinstance(query, str) and bool(query.strip())
    cap = kwargs.get("caption_text")
    has_cap = isinstance(cap, str) and bool(cap.strip())
    if (has_query or has_cap) and search_on():
        current = store.load_active_conversation() if conversation_id is None else int(conversation_id)
        return ReplySearch(query if isinstance(query, str) else "", current, **kwargs)
    return None


def search(query, conversation_id=None, limit=SEARCH_RESULTS, *, verbatim_message_ids=(), excluded_ids=()):
    """Rank exchanges for an explicit transcript search."""
    reply = prepare_search(query, conversation_id, excluded_ids=excluded_ids)
    if reply is None or limit <= 0:
        return []
    ranked, *_ = reply._rank(verbatim_message_ids)
    fresh = {row["id"]: row for row in _candidates([r["id"] for candidate in ranked for r in candidate.rows])}
    found = []
    for candidate in ranked:
        if any(fresh.get(row["id"]) != row for row in candidate.rows):
            continue
        first = candidate.rows[0]
        quotes = {row["role"]: _her_line(row) for row in candidate.rows}
        found.append({"conversation_id": first["conversation_id"], "title": first["title"],
                      "created_at": first["created_at"], "id": first["id"], "score": candidate.score,
                      "user": quotes.get("user", ""), "her": quotes.get("assistant", "")})
        if len(found) >= limit:
            break
    return found


def search_block(query, conversation_id=None, budget=None, *, verbatim_message_ids=(),
                 excluded_ids=(), prompt_messages=()):
    """Render a scene in response to an explicit search request."""
    reply = prepare_search(query, conversation_id, excluded_ids=excluded_ids)
    return reply.block(verbatim_message_ids, prompt_messages, budget=budget, direct=True) if reply else None


# --------------------------------------------------------- learn on leave --

def on_tab_left(previous_id, new_id) -> None:
    """The user switched tabs: ask the memory service to learn from the tab
    they left now (it skips it when fewer than LEARN_ON_LEAVE_MIN new
    messages wait there). Fire-and-forget; never raises."""
    try:
        if previous_id is None or int(previous_id) == int(new_id):
            return
        import cm_bridge
        cm_bridge.learn_now(int(previous_id), min_new=LEARN_ON_LEAVE_MIN)
    except Exception as exc:
        print(f"[Amadeus] learn-on-leave skipped: {exc!r}")
