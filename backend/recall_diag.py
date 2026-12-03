"""Privacy-safe per-reply recall diagnostics (one compact log line per reply).

Records and prints ONLY numeric IDs, rounded scores, counts, timings, and fixed
status tokens for sidecar long-term memory and transcript chat search. Never
prints or stores user text, assistant text, memory text, or file contents.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

# ============================== TUNABLES =====================================
ENABLED = True
LOG_TOP_ITEMS = 4              # max item IDs printed per sidecar section
LOG_TOP_SEARCH_CANDIDATES = 1  # max missed candidate ID/cosine printed on miss
PREFIX = "[Amadeus] Memory"
# =============================================================================

_SIDECAR_STATUSES = frozenset({
    "ok", "empty", "loading", "busy", "timeout", "down", "error", "off",
})
_SEARCH_OUTCOMES = frozenset({
    "hit", "none", "timeout", "busy", "off", "cadence_skip", "budget_skip", "error",
})
_SECTION_SHORT = (
    ("user_summary", "summary"),
    ("user_directives", "dir"),
    ("user_facts", "facts"),
    ("episodic", "ep"),
    ("emotion", "emo"),
)


@dataclass
class ReplyRecallDiag:
    """Mutable per-reply diagnostic bag; emits at most one line per reply."""

    conversation_id: Optional[int] = None
    sidecar: Optional[dict[str, Any]] = None
    search: Optional[dict[str, Any]] = None
    emitted: bool = False


def _int_or_none(value: Any) -> Optional[int]:
    try:
        return None if value is None else int(value)
    except (TypeError, ValueError):
        return None


def _float_or_none(value: Any) -> Optional[float]:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def _format_sidecar(info: Optional[dict[str, Any]]) -> str:
    if not isinstance(info, dict):
        return "sidecar=off"
    status = str(info.get("status") or "off")
    if status not in _SIDECAR_STATUSES:
        status = "error"
    elapsed_ms = _int_or_none(info.get("elapsed_ms"))
    parts: list[str] = []
    if status == "ok":
        chars = _int_or_none(info.get("chars"))
        if chars is not None:
            parts.append(f"{chars}ch")
        sections = info.get("sections")
        if isinstance(sections, dict):
            for key, label in _SECTION_SHORT:
                entries = sections.get(key)
                if not entries:
                    continue
                if key in ("user_summary", "emotion"):
                    parts.append(f"{label}={len(entries)}")
                else:
                    formatted = []
                    for entry in entries[:LOG_TOP_ITEMS]:
                        if not isinstance(entry, dict):
                            continue
                        rid = _int_or_none(entry.get("id"))
                        score = _float_or_none(entry.get("score"))
                        if rid is not None and score is not None:
                            formatted.append(f"{rid}:{score:.2f}")
                        elif rid is not None:
                            formatted.append(str(rid))
                    if formatted:
                        parts.append(f"{label}=[{','.join(formatted)}]")
        if info.get("vector_handed_off"):
            parts.append("vec=1")
    cap_status = info.get("caption_status")
    if cap_status == "ok":
        parts.append("cap=1")
    elif cap_status == "timeout":
        parts.append("cap=timeout")
    if elapsed_ms is not None:
        parts.append(f"{elapsed_ms / 1000.0:.2f}s")
    return f"sidecar={status}({', '.join(parts)})" if parts else f"sidecar={status}"


def _format_search(info: Optional[dict[str, Any]]) -> str:
    if not isinstance(info, dict):
        return "search=off"
    outcome = str(info.get("outcome") or "off")
    if outcome not in _SEARCH_OUTCOMES:
        outcome = "error"
    if outcome == "off":
        return "search=off"
    parts: list[str] = []
    if outcome == "hit":
        conv_id = _int_or_none(info.get("conv_id"))
        anchor_id = _int_or_none(info.get("anchor_id"))
        cosine = _float_or_none(info.get("cosine"))
        if conv_id is not None:
            parts.append(f"conv={conv_id}")
        if anchor_id is not None:
            parts.append(f"msg={anchor_id}")
        if cosine is not None:
            parts.append(f"cos={cosine:.3f}")
        parts.append(f"kw={1 if info.get('keyword') else 0}")
        parts.append(f"direct={1 if info.get('direct') else 0}")
    else:
        top = info.get("top_candidates") or ()
        top_bits = []
        for entry in list(top)[:LOG_TOP_SEARCH_CANDIDATES]:
            if isinstance(entry, (tuple, list)) and len(entry) >= 2:
                mid = _int_or_none(entry[0])
                cos = _float_or_none(entry[1])
                if mid is not None and cos is not None:
                    top_bits.append(f"{mid}:{cos:.3f}")
        if top_bits:
            parts.append(f"top=[{','.join(top_bits)}]")
        if "direct" in info and info["direct"] is not None:
            parts.append(f"direct={1 if info.get('direct') else 0}")
    kept = _int_or_none(info.get("terms_kept"))
    scanned = _int_or_none(info.get("terms_scanned"))
    if kept is not None and scanned is not None:
        parts.append(f"terms={kept}/{scanned}")
    if info.get("vector_reused"):
        parts.append("vec=reuse")
    elapsed_ms = _int_or_none(info.get("elapsed_ms"))
    if elapsed_ms is not None:
        parts.append(f"{elapsed_ms / 1000.0:.2f}s")
    return f"search={outcome}({', '.join(parts)})" if parts else f"search={outcome}"


def format_line(
    chat_id: Optional[int],
    sidecar: Optional[dict[str, Any]] = None,
    search: Optional[dict[str, Any]] = None,
) -> str:
    """Format one compact, privacy-safe log line for a reply."""
    cid = _int_or_none(chat_id)
    chat_part = f"chat={cid}" if cid is not None else "chat=-"
    return f"{PREFIX} {chat_part}: {_format_sidecar(sidecar)} {_format_search(search)}"


def emit(diag: Optional[ReplyRecallDiag]) -> Optional[str]:
    """Print at most one diagnostic line for this reply; return it or None."""
    if not ENABLED or diag is None or diag.emitted:
        return None
    diag.emitted = True
    line = format_line(diag.conversation_id, diag.sidecar, diag.search)
    print(line)
    return line
