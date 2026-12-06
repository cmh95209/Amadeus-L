"""Chat media & attachments gallery (read-only listing + detached cleanup).

Lists sent attachments (and files intentionally kept when their message was
deleted: ``detached = 1``), never unsent composer cards. Every item carries the
exact label Amadeus uses in chat recalls (``source_tags.item_name``), its
conversation title, and whether its original message still exists so the UI can
offer "Show in chat" or "Original message deleted".
"""
from __future__ import annotations

import memory as store
import source_tags

# ============================== TUNABLES =====================================
DEFAULT_LIMIT = 60
MAX_LIMIT = 200
MAX_QUERY_CHARS = 200
CATEGORIES = ("all", "photos", "videos", "documents", "media")
SORTS = ("newest", "oldest", "largest")
# =============================================================================


def _category_of(row: dict) -> str:
    """Classify an attachment row into one of the four Gallery buckets."""
    media_type = (row.get("media_type") or "").strip().lower()
    if media_type in ("gif", "sticker"):
        return "media"
    kind = (row.get("kind") or "").strip().lower()
    if kind == "document":
        return "documents"
    if kind == "video":
        return "videos"
    return "photos"


def _matches_query(row: dict, label: str, conv_title: str, needle: str) -> bool:
    if not needle:
        return True
    haystacks = (
        label,
        row.get("name") or "",
        row.get("caption") or "",
        row.get("media_pack") or "",
        conv_title,
    )
    return any(needle in str(text).casefold() for text in haystacks if text)


def _clamp_limit(limit) -> int:
    try:
        value = int(limit)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT
    return max(1, min(MAX_LIMIT, value))


def _clamp_offset(offset) -> int:
    try:
        value = int(offset)
    except (TypeError, ValueError):
        return 0
    return max(0, value)


def list_items(
    *,
    conversation_id=None,
    category: str = "all",
    query: str = "",
    sort: str = "newest",
    offset: int = 0,
    limit: int = DEFAULT_LIMIT,
) -> dict:
    """Return paginated Gallery items, category counts, and totals."""
    cat = (category or "all").strip().lower()
    if cat not in CATEGORIES:
        cat = "all"
    order = (sort or "newest").strip().lower()
    if order not in SORTS:
        order = "newest"
    needle = (query or "").strip()[:MAX_QUERY_CHARS].casefold()
    page_offset = _clamp_offset(offset)
    page_limit = _clamp_limit(limit)

    conv_filter = None
    if conversation_id is not None and str(conversation_id).strip() != "":
        try:
            conv_filter = int(conversation_id)
        except (TypeError, ValueError):
            conv_filter = None

    conn = store._connect_db()
    try:
        c = conn.cursor()
        store._ensure_messages_table(c)
        store._ensure_attachments_table(c)
        conn.commit()

        cols = ", ".join(f"a.{col.strip()}" for col in store.ATTACHMENT_COLUMNS.split(","))
        sql = (
            f"SELECT {cols}, c.title, CASE WHEN m.id IS NOT NULL THEN 1 ELSE 0 END "
            "FROM attachments a "
            "LEFT JOIN conversations c ON c.id = a.conversation_id "
            "LEFT JOIN messages m ON m.id = a.message_id "
            "WHERE (a.message_id IS NOT NULL OR COALESCE(a.detached, 0) = 1)"
        )
        params = []
        if conv_filter is not None:
            sql += " AND a.conversation_id = ?"
            params.append(conv_filter)
        rows = c.execute(sql, params).fetchall()
    finally:
        conn.close()

    col_count = len(store.ATTACHMENT_COLUMNS.split(","))
    counts = {key: 0 for key in CATEGORIES}
    matched = []
    for raw in rows:
        row = store.attachment_row(raw[:col_count])
        conv_title = str(raw[col_count] or "")
        message_exists = bool(raw[col_count + 1]) and row.get("message_id") is not None
        label = source_tags.item_name(row)
        if not _matches_query(row, label, conv_title, needle):
            continue
        item_cat = _category_of(row)
        counts["all"] += 1
        counts[item_cat] += 1
        if cat == "all" or item_cat == cat:
            matched.append((row, conv_title, message_exists, item_cat))

    if order == "oldest":
        matched.sort(key=lambda entry: (entry[0].get("created_at") or "", int(entry[0]["id"])))
    elif order == "largest":
        matched.sort(
            key=lambda entry: (
                int(entry[0].get("bytes") or 0),
                entry[0].get("created_at") or "",
                int(entry[0]["id"]),
            ),
            reverse=True,
        )
    else:
        matched.sort(
            key=lambda entry: (entry[0].get("created_at") or "", int(entry[0]["id"])),
            reverse=True,
        )

    total = len(matched)
    page = matched[page_offset:page_offset + page_limit]
    ui_items = store.attachments_for_ui([entry[0] for entry in page])
    for ui, (row, conv_title, message_exists, item_cat) in zip(ui_items, page):
        ui["conversation_title"] = conv_title
        ui["message_exists"] = message_exists
        ui["gallery_category"] = item_cat
        if not message_exists:
            ui["message_id"] = None
            ui["detached"] = True
            ui["on_desk"] = False

    return {
        "status": "ok",
        "items": ui_items,
        "counts": counts,
        "total": total,
        "offset": page_offset,
        "limit": page_limit,
        "has_more": page_offset + len(ui_items) < total,
    }


def delete_item(attachment_id: int, *, allow_attached: bool = False) -> dict | None:
    """Delete an attachment from Gallery (and its files on disk).

    By default only detached files (whose original message was deleted) can be
    removed from Gallery so chat messages are not silently stripped of media.
    Returns None if not found, or ``{"deleted": False, "reason": "attached"}``
    when the file still belongs to a live message and ``allow_attached`` is
    False.
    """
    aid = int(attachment_id)
    conn = store._connect_db()
    try:
        c = conn.cursor()
        store._ensure_messages_table(c)
        store._ensure_attachments_table(c)
        conn.commit()
        c.execute("BEGIN IMMEDIATE")
        row = c.execute(
            "SELECT a.id, a.message_id, COALESCE(a.detached, 0), m.id "
            "FROM attachments a LEFT JOIN messages m ON m.id = a.message_id "
            "WHERE a.id = ?",
            (aid,),
        ).fetchone()
        if row is None:
            return None
        _id, msg_id, detached, existing_msg = row
        live_attached = msg_id is not None and existing_msg is not None
        if live_attached and not allow_attached:
            return {"deleted": False, "reason": "attached"}
        # Never touch an unsent composer card via Gallery.
        if msg_id is None and not detached:
            return None
        files = store._delete_attachments(c, "id = ?", (aid,))
        conn.commit()
    finally:
        conn.close()
    store.remove_attachment_files(files)
    return {"deleted": True, "was_attached": live_attached}
