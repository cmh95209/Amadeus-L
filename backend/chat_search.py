"""Conversation search (Telegram/WhatsApp-style keyword + optional meaning mode).

Searches only the currently active (displayed) version of each turn, matching
``memory.load_memory_raw``. Supports Unicode case-insensitive substring matching
across display text, Amadeus's Japanese line, and attachment names/labels/
captions (EN/JA/ZH/MS/TA/HI without space-splitting assumptions). When
``mode="meaning"``, reuses the existing local Qwen3-Embedding-0.6B transcript
vector cache (``transcript_vector_index``) and degrades cleanly to keyword
results whenever the memory sidecar is offline or busy.
"""
from __future__ import annotations

import memory as store
import source_tags
import transcript_vector_index

# ============================== TUNABLES =====================================
DEFAULT_LIMIT = 200
MAX_LIMIT = 500
MAX_QUERY_CHARS = 300
SNIPPET_CONTEXT_CHARS = 56
SNIPPET_MAX_CHARS = 180
MIN_MEANING_COSINE = 0.36
MAX_MEANING_RESULTS = 40
MODES = ("keyword", "meaning")
# =============================================================================


def _clamp_limit(limit) -> int:
    try:
        value = int(limit)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT
    return max(1, min(MAX_LIMIT, value))


def _count_occurrences(text: str, needle: str) -> int:
    if not text or not needle:
        return 0
    return text.casefold().count(needle)


def _make_snippet(text: str, needle: str = "") -> str:
    clean = (text or "").strip()
    if not clean:
        return ""
    if len(clean) <= SNIPPET_MAX_CHARS:
        return clean
    if not needle:
        return clean[:SNIPPET_MAX_CHARS - 1].rstrip() + "…"
    folded_pos = clean.casefold().find(needle)
    pos = 0
    if folded_pos >= 0:
        for pos, character in enumerate(clean):
            folded_pos -= len(character.casefold())
            if folded_pos < 0:
                break
    start = max(0, pos - SNIPPET_CONTEXT_CHARS)
    end = min(len(clean), start + SNIPPET_MAX_CHARS)
    if end - start < SNIPPET_MAX_CHARS and start > 0:
        start = max(0, end - SNIPPET_MAX_CHARS)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(clean) else ""
    return prefix + clean[start:end].strip() + suffix


def _active_messages(conversation_id=None) -> list[dict]:
    """Load the displayed active message rows (same version rule as load_memory_raw)."""
    conn = store._connect_db()
    try:
        c = conn.cursor()
        store._ensure_messages_table(c)
        store._ensure_attachments_table(c)
        conn.commit()

        conv_titles = {
            int(cid): str(title or "")
            for cid, title in c.execute("SELECT id, title FROM conversations").fetchall()
        }
        sql = (
            "SELECT id, role, content, created_at, japanese, active, conversation_id, "
            "greeting, greeting_group, aside, touch, reply_to, turn "
            "FROM messages"
        )
        params = []
        if conversation_id is not None:
            sql += " WHERE conversation_id = ?"
            params.append(int(conversation_id))
        sql += " ORDER BY conversation_id ASC, id ASC"
        rows = c.execute(sql, params).fetchall()

        by_conv: dict[int, list] = {}
        for row in rows:
            by_conv.setdefault(int(row[6]), []).append(row)

        selected = []
        user_ids = []
        for conv_id, conv_rows in by_conv.items():
            by_id = {r[0]: r for r in conv_rows}
            tuples = [
                (r[0], r[1], 1 if (r[7] or r[9] or r[10] is not None) else 0, r[8], r[11])
                for r in conv_rows
            ]
            for turn_ids in store._group_reply_turns(tuples):
                if len(turn_ids) > 1:
                    actives = [
                        mid for mid in turn_ids
                        if (by_id[mid][5] if by_id[mid][5] is not None else 1) == 1
                    ]
                    mid = actives[-1] if actives else turn_ids[-1]
                else:
                    mid = turn_ids[0]
                row = by_id[mid]
                selected.append((conv_id, row))
                if row[1] == "user":
                    user_ids.append(mid)

        attached = store._attachments_by_message(c, user_ids)
        cutoff_row = c.execute("SELECT cutoff FROM action_line_migration WHERE id = 1").fetchone()
        action_cutoff = cutoff_row[0] if cutoff_row else None
    finally:
        conn.close()

    out = []
    for conv_id, row in selected:
        mid, role, content, created_at, japanese, _active, _cid, greeting, _gg, aside, touch, _rt, turn = row
        out.append({
            "id": int(mid),
            "conversation_id": conv_id,
            "conversation_title": conv_titles.get(conv_id, ""),
            "role": role,
            # The vector index hashes the original SQLite values, including NULL and whitespace.
            "content": content,
            "japanese": japanese,
            "created_at": created_at or "",
            "is_touch": touch is not None,
            "is_greeting": bool(greeting),
            "is_aside": bool(aside),
            "turn": turn,
            "action_cutoff": action_cutoff,
            "attachments": attached.get(mid, []),
        })
    return out


def _attachment_match(row: dict, needle: str) -> str:
    """Return the first attachment label/name matching needle, or ''."""
    for att in row.get("attachments") or []:
        label = source_tags.item_name(att)
        for text in (label, att.get("name") or "", att.get("caption") or "", att.get("media_pack") or ""):
            if text and needle in str(text).casefold():
                name = (att.get("name") or "").strip()
                return f"{label} ({name})" if name and name != label else label
    return ""


def _keyword_hit(row: dict, needle: str) -> dict | None:
    content = row["content"] or ""
    japanese = (row["japanese"] or "").strip() if row["role"] == "assistant" else ""
    c_hits = _count_occurrences(content, needle)
    j_hits = _count_occurrences(japanese, needle)
    att_hit = _attachment_match(row, needle)
    if not c_hits and not j_hits and not att_hit:
        return None
    fields = []
    if c_hits:
        fields.append("content")
    if j_hits:
        fields.append("japanese")
    if att_hit:
        fields.append("attachment")
    snippet_source = content if c_hits else (japanese if j_hits else (att_hit or content))
    return {
        "id": row["id"],
        "conversation_id": row["conversation_id"],
        "conversation_title": row["conversation_title"],
        "role": row["role"],
        "created_at": row["created_at"],
        "snippet": _make_snippet(snippet_source, needle),
        "matched_fields": fields,
        "match_count": max(1, c_hits + j_hits),
        "match_kind": "keyword",
        "score": None,
        "matched_attachment": att_hit or None,
    }


def _meaning_hits(query: str, active_by_id: dict[int, dict]) -> tuple[dict[int, float], str]:
    """Query the existing local transcript vector index; soft-fail when unavailable."""
    try:
        search_job = transcript_vector_index.begin_query(query, frozenset(), store.PATH_TO_MEMORY)
    except Exception:
        return {}, "unavailable"
    if search_job is None:
        return {}, "unavailable"
    raw_hits = search_job.hits(frozenset())
    status = search_job.status
    if status != "ok":
        return {}, status
    scored: dict[int, float] = {}
    for mid, (digest, cosine) in (raw_hits or {}).items():
        row = active_by_id.get(int(mid))
        if row is None or cosine < MIN_MEANING_COSINE:
            continue
        if transcript_vector_index.content_hash(row) != digest:
            continue
        scored[int(mid)] = round(float(cosine), 4)
    return scored, "ok"


def search(
    query: str,
    *,
    conversation_id=None,
    mode: str = "keyword",
    limit: int = DEFAULT_LIMIT,
) -> dict:
    """Search active chat messages by keyword or (optionally) by meaning."""
    clean = (query or "").strip()[:MAX_QUERY_CHARS]
    chosen_mode = (mode or "keyword").strip().lower()
    if chosen_mode not in MODES:
        chosen_mode = "keyword"
    cap = _clamp_limit(limit)

    conv_filter = None
    if conversation_id is not None and str(conversation_id).strip() != "":
        try:
            conv_filter = int(conversation_id)
        except (TypeError, ValueError):
            conv_filter = None

    if not clean:
        return {
            "status": "ok",
            "query": "",
            "mode": chosen_mode,
            "scope": "chat" if conv_filter is not None else "all",
            "results": [],
            "total": 0,
            "meaning_status": None,
        }

    needle = clean.casefold()
    rows = _active_messages(conv_filter)
    active_by_id = {row["id"]: row for row in rows}

    keyword_by_id: dict[int, dict] = {}
    for row in rows:
        hit = _keyword_hit(row, needle)
        if hit is not None:
            keyword_by_id[row["id"]] = hit

    meaning_status = None
    if chosen_mode == "meaning":
        semantic_scores, meaning_status = _meaning_hits(clean, active_by_id)
        combined = []
        for mid, hit in keyword_by_id.items():
            entry = dict(hit)
            if mid in semantic_scores:
                entry["match_kind"] = "both"
                entry["score"] = semantic_scores[mid]
            combined.append(entry)
        semantic_only = [
            (score, mid)
            for mid, score in semantic_scores.items()
            if mid not in keyword_by_id
        ]
        semantic_only.sort(key=lambda pair: (-pair[0], -pair[1]))
        for score, mid in semantic_only[:MAX_MEANING_RESULTS]:
            row = active_by_id[mid]
            snippet_source = row["content"] or row["japanese"]
            combined.append({
                "id": row["id"],
                "conversation_id": row["conversation_id"],
                "conversation_title": row["conversation_title"],
                "role": row["role"],
                "created_at": row["created_at"],
                "snippet": _make_snippet(snippet_source),
                "matched_fields": ["meaning"],
                "match_count": 1,
                "match_kind": "meaning",
                "score": score,
                "matched_attachment": None,
            })
        # Rank exact+meaning first, then exact keyword, then meaning by score, newest first on ties.
        def _rank(item: dict):
            kind = item["match_kind"]
            tier = 2 if kind == "both" else (1 if kind == "keyword" else 0)
            score = item["score"] if item["score"] is not None else 0.0
            return (-tier, -score, -int(item["id"]))

        combined.sort(key=_rank)
        results = combined
    else:
        results = list(keyword_by_id.values())
        if conv_filter is not None:
            # Single chat: chronological (oldest -> newest) so ▲ steps older and ▼ steps newer.
            results.sort(key=lambda item: int(item["id"]))
        else:
            # All chats: newest matches first for quick browsing.
            results.sort(key=lambda item: (item["created_at"], int(item["id"])), reverse=True)

    total = len(results)
    if total > cap:
        # In single-chat keyword mode keep the NEWEST `cap` matches in chronological order.
        results = results[-cap:] if (chosen_mode == "keyword" and conv_filter is not None) else results[:cap]

    return {
        "status": "ok",
        "query": clean,
        "mode": chosen_mode,
        "scope": "chat" if conv_filter is not None else "all",
        "results": results,
        "total": total,
        "truncated": total > len(results),
        "meaning_status": meaning_status,
    }
