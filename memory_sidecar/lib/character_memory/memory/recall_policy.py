"""Sidecar memory relevance calibration and relevance-first ranking policy.

Ensures directly relevant facts and episodes beat unrelated high-importance or
high-emotion memories, while preserving salience/recency/mood as clean
tie-breakers when relevance is comparable.
"""
from __future__ import annotations

import math
import unicodedata
from typing import Any, Callable, Mapping

# ============================== TUNABLES =====================================
# Hybrid fusion confidence calibration (rag/fusion.py):
# Qwen3-Embedding-0.6B raw cosines: unrelated ~0.20-0.30, cross-lingual JA->EN
# relevant hits start around ~0.30-0.35. 0.25 suppresses noise without zeroing
# cross-lingual matches.
DENSE_CONF_FLOOR = 0.25
# Prevent a weak single-common-word BM25 hit from claiming full 1.0 confidence.
BM25_MIN_STRONG_SCORE = 1.5
# Cap raw BM25 confidence when dense similarity did NOT corroborate the hit
# (prevents stop-word soup in long conversational prompts from claiming 1.0).
BM25_MAX_ALONE_CONF = 0.45
# Across multiple query texts (e.g. typed + caption or follow-up), combine by
# "max" instead of probabilistic OR so multi-query windows do not saturate to 1.0.
QUERY_COMBINE = "max"

# Language-agnostic rare-entity lexical boost (memory/structured.py):
# Splits script transitions (so "聊过的Bridget是谁吗" extracts "bridget"),
# drops common stop words (> 8% of rows), and gives ultra-rare entity matches
# (<= 4% of rows) strong relevance so a single name beats 10 common filler words.
RARE_ENTITY_MIN_ROWS = 10
RARE_ENTITY_COMMON_SHARE = 0.08
RARE_ENTITY_MAX_SHARE = 0.04
RARE_ENTITY_MAX_MIN_HITS = 6
RARE_ENTITY_MIN_CHARS = 3
RARE_ENTITY_IDF_POWER = 1.5
RARE_ENTITY_MAX_REL = 0.95
# Conversational stop-word filter against the user's own `messages` table:
# everyday words ("just", "one", "try", "what", "test", "old", "conversations")
# can look rare inside third-person summaries while being common in real chats.
RARE_ENTITY_MSG_MIN_TOTAL = 30
RARE_ENTITY_MSG_COMMON_SHARE = 0.008
RARE_ENTITY_MSG_COMMON_MIN = 12

# Structured memory ranking (memory/structured.py, memory/episodic.py):
# Final score = (relevance ** RELEVANCE_SHARPEN) * (SALIENCE_FLOOR + (1 - SALIENCE_FLOOR) * norm_salience)
#               + ZERO_REL_TIEBREAK * norm_salience
RELEVANCE_SHARPEN = 2.0
SALIENCE_FLOOR = 0.30
ZERO_REL_TIEBREAK = 1e-4

# Episodic mood congruence multiplier: 1.0 + EPISODIC_MOOD_WEIGHT * similarity
# (was implicit 1.0, which doubled unrelated neutral episodes in neutral mood).
EPISODIC_MOOD_WEIGHT = 0.20

# Keep 1 sticky slot for high-importance user_facts, but do not let unrelated
# old episodes steal an episodic recall slot.
EPISODIC_STICKY_RESERVE = False
# =============================================================================

_UNSPACED_PREFIXES = (
    "CJK", "HIRAGANA", "KATAKANA", "HANGUL", "THAI", "LAO",
    "KHMER", "MYANMAR", "TIBETAN", "HALFWIDTH KATAKANA",
    "IDEOGRAPHIC", "YI ", "BOPOMOFO",
)
_unspaced_cache: dict[str, bool] = {}


def _is_word_char(ch: str) -> bool:
    if ch == "_" or ch.isalnum():
        return True
    return unicodedata.category(ch) in ("Mn", "Mc", "Me")


def _is_unspaced(ch: str) -> bool:
    hit = _unspaced_cache.get(ch)
    if hit is None:
        hit = unicodedata.name(ch, "").startswith(_UNSPACED_PREFIXES)
        _unspaced_cache[ch] = hit
    return hit


def _extract_tokens(text: str) -> list[str]:
    """Extract language-agnostic tokens, splitting at unspaced/spaced script boundaries."""
    norm = unicodedata.normalize("NFKC", text or "").casefold()
    out: list[str] = []
    seen: set[str] = set()
    piece = ""
    kind: bool | None = None

    def flush():
        nonlocal piece
        if not piece:
            return
        if kind:
            for i in range(len(piece) - 1):
                bg = piece[i:i + 2]
                if bg not in seen:
                    seen.add(bg)
                    out.append(bg)
        elif len(piece) >= int(RARE_ENTITY_MIN_CHARS):
            if piece not in seen:
                seen.add(piece)
                out.append(piece)
        piece = ""

    for ch in norm:
        if not _is_word_char(ch):
            flush()
            kind = None
            continue
        k = _is_unspaced(ch)
        if kind is not None and k != kind:
            flush()
        piece += ch
        kind = k
    flush()
    return out


def _match_token(text: str, tok: str, *, unspaced: bool) -> bool:
    if tok not in text:
        return False
    if unspaced:
        return True
    tlen = len(text)
    nlen = len(tok)
    pos = text.find(tok)
    while pos != -1:
        left_ok = (pos == 0) or (not _is_word_char(text[pos - 1])) or _is_unspaced(text[pos - 1])
        end = pos + nlen
        right_ok = (end == tlen) or (not _is_word_char(text[end])) or _is_unspaced(text[end])
        if left_ok and right_ok:
            return True
        pos = text.find(tok, pos + 1)
    return False


_msg_df_cache: dict[tuple[int, int, str], int] = {}


def _is_common_in_messages(store: Any, token: str) -> bool:
    """True when ``token`` is a frequent everyday word in the user's own chats."""
    if store is None:
        return False
    try:
        rows = store.execute("SELECT COUNT(*) AS n FROM messages")
        total = int(rows[0]["n"]) if rows else 0
    except Exception:
        return False
    if total < int(RARE_ENTITY_MSG_MIN_TOTAL):
        return False
    cache_key = (id(store), total, token)
    df_msg = _msg_df_cache.get(cache_key)
    if df_msg is None:
        try:
            # For longer spaced words (5+ chars), stem off up to 2 trailing chars
            # when checking chat frequency so "conversations" sees "conversation"
            # and "testing" sees "test", preventing everyday chat words from
            # masquerading as rare entities in third-person summaries.
            unsp = any(_is_unspaced(ch) for ch in token)
            stem = token[:-1] if (not unsp and len(token) >= 5 and token.endswith("s")) else token
            like_pat = f"%{stem}%"
            hit_rows = store.execute(
                "SELECT COUNT(*) AS n FROM messages WHERE lower(content) LIKE ?",
                [like_pat],
            )
            df_msg = int(hit_rows[0]["n"]) if hit_rows else 0
        except Exception:
            return False
        if len(_msg_df_cache) >= 2048:
            _msg_df_cache.clear()
        _msg_df_cache[cache_key] = df_msg
    cut = max(int(RARE_ENTITY_MSG_COMMON_MIN), int(float(RARE_ENTITY_MSG_COMMON_SHARE) * total))
    return df_msg > cut


def rare_entity_relevance(
    queries: list[tuple[str, float]],
    rows_by_id: Mapping[int, dict[str, Any]],
    text_fn: Callable[[dict[str, Any]], str],
    *,
    store: Any = None,
) -> dict[int, float]:
    """Return ``{row_id: relevance}`` for rows matching ultra-rare query entities.

    Works identically across English, Japanese, Chinese, Malay, Tamil, Hindi,
    and mixed-script queries (e.g. '聊过的Bridget是谁吗') without stop-word lists.
    """
    n = len(rows_by_id)
    if n < int(RARE_ENTITY_MIN_ROWS) or not queries:
        return {}
    max_w = max((float(w) for _, w in queries if w > 0.0), default=0.0)
    if max_w <= 0.0:
        return {}

    norm_rows = {
        rid: unicodedata.normalize("NFKC", text_fn(row) or "").casefold()
        for rid, row in rows_by_id.items()
    }
    rare_cut = min(
        max(1, int(n * 0.20)),
        max(int(RARE_ENTITY_MAX_MIN_HITS), int(float(RARE_ENTITY_MAX_SHARE) * n)),
    )
    common_cut = max(rare_cut + 1, int(float(RARE_ENTITY_COMMON_SHARE) * n))

    best_rel: dict[int, float] = {}
    for q_text, q_w in queries:
        if q_w <= 0.0:
            continue
        w_scale = max(0.0, min(1.0, float(q_w) / max_w))
        tokens = _extract_tokens(q_text)
        if not tokens:
            continue
        term_hits: list[tuple[str, list[int], float]] = []
        norm_q = unicodedata.normalize("NFKC", q_text or "").casefold()
        for tok in tokens:
            unsp = any(_is_unspaced(ch) for ch in tok)
            matched_ids = [rid for rid, rtxt in norm_rows.items() if _match_token(rtxt, tok, unspaced=unsp)]
            df = len(matched_ids)
            if df <= 0 or df > common_cut:
                continue
            if df <= rare_cut:
                if _is_common_in_messages(store, tok):
                    continue
                idf = math.log((n + 1) / (df + 0.5))
                weight = idf ** float(RARE_ENTITY_IDF_POWER)
                if not unsp and norm_q.count(tok) >= 2:
                    weight *= 1.25
                term_hits.append((tok, matched_ids, weight))
        if not term_hits:
            continue
        row_scores: dict[int, float] = {}
        for _, matched_ids, weight in term_hits:
            for rid in matched_ids:
                row_scores[rid] = row_scores.get(rid, 0.0) + weight
        max_row = max(row_scores.values(), default=0.0)
        if max_row <= 0.0:
            continue
        for rid, sc in row_scores.items():
            rel = float(RARE_ENTITY_MAX_REL) * (sc / max_row) * w_scale
            if rel > best_rel.get(rid, 0.0):
                best_rel[rid] = rel
    return best_rel


def dense_confidence(similarity: float, min_dense_similarity: float | None = None) -> float:
    """Map raw dense cosine similarity into calibrated ``[0, 1]`` confidence."""
    sim = float(similarity)
    floor = float(DENSE_CONF_FLOOR) if min_dense_similarity is None else max(
        float(min_dense_similarity), float(DENSE_CONF_FLOOR)
    )
    if floor >= 1.0:
        return 0.0
    return max(0.0, min(1.0, (sim - floor) / (1.0 - floor)))


def lexical_confidence(lexical_score: float, best_lexical: float) -> float:
    """Map raw BM25 score into calibrated ``[0, 1]`` confidence."""
    score = max(0.0, float(lexical_score))
    denom = max(float(best_lexical), float(BM25_MIN_STRONG_SCORE))
    if denom <= 0.0:
        return 0.0
    return max(0.0, min(1.0, score / denom))


def rank_score(
    *,
    relevance: float,
    salience: float,
    max_salience: float,
) -> float:
    """Relevance-primary score with bounded normalized salience tie-breaking."""
    rel = max(0.0, min(1.0, float(relevance)))
    norm_sal = (
        max(0.0, min(1.0, float(salience) / float(max_salience)))
        if max_salience > 0.0
        else 0.0
    )
    salience_factor = float(SALIENCE_FLOOR) + (1.0 - float(SALIENCE_FLOOR)) * norm_sal
    return (rel ** float(RELEVANCE_SHARPEN)) * salience_factor + float(ZERO_REL_TIEBREAK) * norm_sal
